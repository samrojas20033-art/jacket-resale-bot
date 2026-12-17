"""Consultas web seguras: la base de todo lo que sale a internet.

- Un link solo vale si empieza por `http://` o `https://` y apunta a una dirección pública
  (nunca `localhost`, `127.0.0.1` ni la red local). Se revisa en cada redirección.
- La conexión real queda fijada a la dirección ya revisada, para que un nombre que cambia de
  dirección entre la revisión y la conexión no pueda colarse hacia la red local.
- Tiempo límite, tamaño máximo de la respuesta y reintentos con espera creciente.
- Si el sitio dice "no" (403, 429...), no se insiste ni se intenta evadir.
Las pruebas pasan un transporte simulado: nunca usan internet.
"""

import ipaddress
import socket
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests
import urllib3
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.util import connection as util_conexion

AGENTE = "BarbourBot/1.0"
PUERTOS_PERMITIDOS = frozenset({80, 443})
LARGO_MAXIMO_LINK = 2048
TAMANO_MAXIMO_RESPUESTA = 2 * 1024 * 1024
REDIRECCIONES_MAXIMAS = 5
ESPERA_INICIAL_S = 1.0


class LinkNoPermitidoError(ValueError):
    """El link no es seguro de abrir (esquema, dirección local, puerto raro...)."""


class ErrorDeRedError(Exception):
    """No se pudo hablar con el sitio (sin conexión, tiempo agotado, respuesta rara)."""


@dataclass(frozen=True, slots=True)
class RespuestaCruda:
    """Lo que devuelve un transporte: una sola respuesta, sin seguir redirecciones."""

    estado: int
    encabezados: Mapping[str, str]
    cuerpo: bytes


@dataclass(frozen=True, slots=True)
class RespuestaWeb:
    estado: int
    encabezados: Mapping[str, str]
    cuerpo: bytes
    url_final: str


Transporte = Callable[[str, float, int], RespuestaCruda]
Resolver = Callable[[str, int], list[str]]
Dormir = Callable[[float], None]


def direccion_publica(texto: str) -> bool:
    """True solo si es una dirección de internet pública (no local, privada ni reservada)."""
    try:
        ip = ipaddress.ip_address(texto.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.sixtofour is not None:
            ip = ip.sixtofour
        elif ip.teredo is not None or ip in ipaddress.ip_network("64:ff9b::/96"):
            return False
    return ip.is_global and not ip.is_multicast


def resolver_real(host: str, puerto: int) -> list[str]:
    """Las direcciones a las que apunta un nombre (también entiende 2130706433 y 0x7f.1)."""
    try:
        return [str(ipaddress.ip_address(host))]  # ya es un número: no hace falta preguntar
    except ValueError:
        pass
    try:
        datos = socket.getaddrinfo(host, puerto, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise ErrorDeRedError("No encontré esa dirección de internet") from error
    return sorted({str(d[4][0]) for d in datos})


def resolver_simulado(host: str, puerto: int) -> list[str]:
    """Para pruebas y demostración: todo nombre apunta a una dirección pública de ejemplo."""
    del host, puerto
    return ["93.184.216.34"]


def _revisar_direcciones(direcciones: list[str]) -> None:
    if not direcciones or not all(direccion_publica(d) for d in direcciones):
        raise LinkNoPermitidoError(
            "Ese link apunta a este computador o a una red local; solo abro links públicos"
        )


def validar_url(url: str, resolver: Resolver = resolver_real) -> str:
    """Devuelve el link si es seguro de abrir; si no, `LinkNoPermitidoError`."""
    if not isinstance(url, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise LinkNoPermitidoError("El link debe ser texto")
    limpio = url.strip()
    if not limpio or len(limpio) > LARGO_MAXIMO_LINK:
        raise LinkNoPermitidoError("El link está vacío o es demasiado largo")
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in limpio):
        raise LinkNoPermitidoError("El link tiene espacios o caracteres no permitidos")
    try:
        partes = urlsplit(limpio)
        puerto = partes.port
    except ValueError as error:
        raise LinkNoPermitidoError("No entiendo este link") from error
    if partes.scheme not in ("http", "https"):
        raise LinkNoPermitidoError("El link debe empezar por http:// o https://")
    if not partes.hostname:
        raise LinkNoPermitidoError("El link no tiene dirección de sitio")
    if partes.username is not None or partes.password is not None:
        raise LinkNoPermitidoError("El link no puede traer usuario ni clave")
    por_defecto = 443 if partes.scheme == "https" else 80
    if (puerto or por_defecto) not in PUERTOS_PERMITIDOS:
        raise LinkNoPermitidoError("El link usa un puerto no permitido")
    _revisar_direcciones(resolver(partes.hostname, puerto or por_defecto))
    return limpio


def _es_redireccion(estado: int) -> bool:
    return estado in (301, 302, 303, 307, 308)


def obtener(
    url: str,
    *,
    transporte: Transporte,
    resolver: Resolver = resolver_real,
    timeout_s: float = 10.0,
    max_bytes: int = TAMANO_MAXIMO_RESPUESTA,
    max_redirecciones: int = REDIRECCIONES_MAXIMAS,
    reintentos: int = 0,
    dormir: Dormir = time.sleep,
) -> RespuestaWeb:
    """Descarga `url` siguiendo redirecciones a mano, revisando cada destino.

    Reintenta (con espera creciente) solo fallos de red y errores 5xx. Un 4xx, incluido
    403 o 429, se devuelve tal cual: no se insiste.
    """
    actual = url
    for _ in range(max_redirecciones + 1):
        actual = validar_url(actual, resolver)
        respuesta = _pedir_con_reintentos(
            actual, transporte, timeout_s, max_bytes, reintentos, dormir
        )
        encabezados = {k.lower(): v for k, v in respuesta.encabezados.items()}
        if not _es_redireccion(respuesta.estado):
            return RespuestaWeb(respuesta.estado, encabezados, respuesta.cuerpo, actual)
        destino = encabezados.get("location")
        if not destino:
            raise ErrorDeRedError("El sitio mandó a otra página sin decir a cuál")
        actual = urljoin(actual, destino)
    raise ErrorDeRedError("El link da demasiadas vueltas (redirecciones)")


def _pedir_con_reintentos(
    url: str,
    transporte: Transporte,
    timeout_s: float,
    max_bytes: int,
    reintentos: int,
    dormir: Dormir,
) -> RespuestaCruda:
    espera = ESPERA_INICIAL_S
    for intento in range(reintentos + 1):
        ultimo = intento == reintentos
        try:
            respuesta = transporte(url, timeout_s, max_bytes)
        except ErrorDeRedError:
            if ultimo:
                raise
        else:
            if respuesta.estado < 500 or ultimo:
                return respuesta
        dormir(espera)
        espera *= 2
    raise AssertionError("inalcanzable")  # pragma: no cover


# --- Transporte real: conexión fijada a la dirección revisada ---------------------------


class _ConexionFijada:
    """Mezcla para las conexiones de urllib3: revisa y fija la dirección al conectar."""

    def _new_conn(self) -> socket.socket:
        host: str = self._dns_host  # pyright: ignore[reportAttributeAccessIssue]
        puerto: int = self.port  # pyright: ignore[reportAttributeAccessIssue]
        direcciones = resolver_real(host, puerto)
        _revisar_direcciones(direcciones)
        return util_conexion.create_connection(
            (direcciones[0], puerto),
            self.timeout,  # pyright: ignore[reportAttributeAccessIssue]
            source_address=self.source_address,  # pyright: ignore[reportAttributeAccessIssue]
            socket_options=self.socket_options,  # pyright: ignore[reportAttributeAccessIssue]
        )


class _HTTPFijada(_ConexionFijada, HTTPConnection):
    pass


class _HTTPSFijada(_ConexionFijada, HTTPSConnection):
    pass


class _PoolHTTPFijado(HTTPConnectionPool):
    ConnectionCls = _HTTPFijada  # pyright: ignore[reportAssignmentType]


class _PoolHTTPSFijado(HTTPSConnectionPool):
    ConnectionCls = _HTTPSFijada  # pyright: ignore[reportAssignmentType]


class _AdaptadorFijado(HTTPAdapter):
    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": _PoolHTTPFijado,
            "https": _PoolHTTPSFijado,
        }


def _pedir_fijado(
    metodo: str,
    url: str,
    encabezados: Mapping[str, str],
    cuerpo: bytes | None,
    timeout_s: float,
    max_bytes: int,
) -> RespuestaCruda:
    """Una sola consulta, sin redirecciones, sin cookies y sin proxies del sistema."""
    with requests.Session() as sesion:
        sesion.trust_env = False
        sesion.mount("http://", _AdaptadorFijado(max_retries=0))
        sesion.mount("https://", _AdaptadorFijado(max_retries=0))
        try:
            respuesta = sesion.request(
                metodo,
                url,
                headers=dict(encabezados),
                data=cuerpo,
                timeout=timeout_s,
                allow_redirects=False,
                stream=True,
            )
            try:
                leido = respuesta.raw.read(max_bytes, decode_content=True)
                return RespuestaCruda(respuesta.status_code, dict(respuesta.headers), leido)
            finally:
                respuesta.close()
        except LinkNoPermitidoError:
            raise
        except (requests.RequestException, urllib3.exceptions.HTTPError, OSError) as error:
            raise ErrorDeRedError("No pude conectarme con el sitio") from error


def transporte_real(url: str, timeout_s: float, max_bytes: int) -> RespuestaCruda:
    """Una consulta GET a una página o a datos públicos."""
    encabezados = {"User-Agent": AGENTE, "Accept": "text/html,application/json;q=0.9"}
    return _pedir_fijado("GET", url, encabezados, None, timeout_s, max_bytes)


def transporte_imagen_real(url: str, timeout_s: float, max_bytes: int) -> RespuestaCruda:
    """Una consulta GET a una foto pública."""
    encabezados = {"User-Agent": AGENTE, "Accept": "image/avif,image/webp,image/*;q=0.9"}
    return _pedir_fijado("GET", url, encabezados, None, timeout_s, max_bytes)


# (método, url, encabezados, cuerpo, tiempo límite, tamaño máximo)
TransporteApi = Callable[[str, str, Mapping[str, str], bytes | None, float, int], RespuestaCruda]


def transporte_api_real(
    metodo: str,
    url: str,
    encabezados: Mapping[str, str],
    cuerpo: bytes | None,
    timeout_s: float,
    max_bytes: int,
) -> RespuestaCruda:
    """Una consulta a una API oficial, con sus propios encabezados. Solo `https`."""
    if urlsplit(url).scheme != "https":
        raise LinkNoPermitidoError("Las API solo se consultan por https")
    todos = {"User-Agent": AGENTE, **encabezados}
    return _pedir_fijado(metodo, url, todos, cuerpo, timeout_s, max_bytes)
