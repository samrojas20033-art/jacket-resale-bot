"""eBay: la Browse API con token de aplicación (client credentials).

- El token dura unas 2 horas y se reutiliza: eBay limita cuántos se pueden pedir al día.
- Cada llamada avisa antes de salir (`antes_de_llamar`), para contarla y parar antes del límite.
- Si eBay dice que no (401 repetido, 403, 429...), no se insiste. Solo se reintentan las fallas
  de conexión y del sitio (5xx).
- Los mensajes de error los escribe el bot: nunca repiten el texto que mandó eBay, las llaves
  ni el token.

El código postal va codificado dentro de `X-EBAY-C-ENDUSERCTX`; falta confirmarlo con la primera
búsqueda real (si estuviera mal, eBay responde con el error 11020).
"""

import base64
import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol
from urllib.parse import quote, urlencode

from integraciones.red import (
    ESPERA_INICIAL_S,
    Dormir,
    ErrorDeRedError,
    LinkNoPermitidoError,
    RespuestaCruda,
    TransporteApi,
    transporte_api_real,
)
from nucleo.fechas import Reloj, ahora_utc

URL_BASE = "https://api.ebay.com"
RUTA_TOKEN = "/identity/v1/oauth2/token"  # noqa: S105  # nosec B105
RUTA_BUSQUEDA = "/buy/browse/v1/item_summary/search"
PERMISO = "https://api.ebay.com/oauth/api_scope"
MERCADO = "EBAY_US"
MARGEN_DEL_TOKEN = timedelta(minutes=5)
REINTENTOS = 2
TIEMPO_LIMITE_S = 20.0
TAMANO_MAXIMO = 8 * 1024 * 1024
_RUTAS_PERMITIDAS = ("/buy/", "/commerce/")
_ERROR_DEL_CODIGO_POSTAL = 11020


class EbayError(ErrorDeRedError):
    """eBay no dio lo que se pidió; el mensaje lo escribe el bot."""

    def __init__(self, mensaje: str, numeros: tuple[int, ...] = ()) -> None:
        super().__init__(mensaje)
        self.numeros = numeros  # los códigos de error que mandó eBay


class LlavesFaltanError(EbayError):
    """No están las dos llaves de eBay."""


class LlavesRechazadasError(EbayError):
    """eBay no aceptó las llaves."""


class AccesoDenegadoError(EbayError):
    """La cuenta no tiene permiso para esta consulta."""


class LimiteDeEbayError(EbayError):
    """eBay dijo que ya son demasiadas consultas."""


class PausaPorLimiteError(EbayError):
    """El bot paró antes de llegar al límite diario."""


class NoExisteError(EbayError):
    """El anuncio ya no está."""


class RespuestaEbayInvalidaError(EbayError):
    """eBay respondió algo que no entiendo."""


class ConexionBloqueadaError(EbayError):
    """La dirección de eBay lleva a este computador o a la red local (VPN o DNS raro)."""


# Con estos no tiene sentido seguir pidiendo cosas.
ERRORES_QUE_CORTAN = (
    LlavesFaltanError,
    LlavesRechazadasError,
    AccesoDenegadoError,
    LimiteDeEbayError,
    PausaPorLimiteError,
)


@dataclass(frozen=True, slots=True)
class Credenciales:
    client_id: str
    client_secret: str = field(repr=False)

    def huella(self) -> str:
        """Para saber si un token guardado es de estas mismas llaves, sin guardarlas."""
        return hashlib.sha256(self.client_id.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Token:
    valor: str = field(repr=False)
    vence: datetime


class AlmacenToken(Protocol):
    def leer(self, huella: str) -> Token | None: ...
    def guardar(self, huella: str, token: Token) -> None: ...
    def borrar(self) -> None: ...


class AlmacenEnMemoria:
    def __init__(self) -> None:
        self._guardado: tuple[str, Token] | None = None

    def leer(self, huella: str) -> Token | None:
        if self._guardado is None or self._guardado[0] != huella:
            return None
        return self._guardado[1]

    def guardar(self, huella: str, token: Token) -> None:
        self._guardado = (huella, token)

    def borrar(self) -> None:
        self._guardado = None


# Recibe el grupo de límite ("browse" o "getitems": eBay los cuenta aparte).
AntesDeLlamar = Callable[[str], None]


def _leer_json(respuesta: RespuestaCruda) -> dict[str, object]:
    try:
        datos = json.loads(respuesta.cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RespuestaEbayInvalidaError("eBay no devolvió datos legibles") from error
    if not isinstance(datos, dict):
        raise RespuestaEbayInvalidaError("eBay devolvió datos con otra forma")
    return datos  # pyright: ignore[reportUnknownVariableType]


def _numeros_de_error(respuesta: RespuestaCruda) -> list[int]:
    try:
        errores = _leer_json(respuesta).get("errors")
    except RespuestaEbayInvalidaError:
        return []
    if not isinstance(errores, list):
        return []
    numeros: list[int] = []
    for error in errores:  # pyright: ignore[reportUnknownVariableType]
        numero = error.get("errorId") if isinstance(error, dict) else None  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
        if isinstance(numero, int):
            numeros.append(numero)
    return numeros


def _rechazo(respuesta: RespuestaCruda) -> EbayError:
    estado = respuesta.estado
    if estado == 401:
        return LlavesRechazadasError("eBay no aceptó las llaves (código 401)")
    if estado == 403:
        return AccesoDenegadoError("eBay no le da permiso a esta cuenta (código 403)")
    if estado == 429:
        return LimiteDeEbayError("eBay dice que ya son demasiadas consultas (código 429)")
    numeros = tuple(_numeros_de_error(respuesta))
    if estado == 404:
        return NoExisteError("eBay dice que eso ya no existe (código 404)", numeros)
    if _ERROR_DEL_CODIGO_POSTAL in numeros:
        return EbayError("eBay no entendió el código postal del casillero (error 11020)")
    detalle = f", error {', '.join(map(str, numeros))}" if numeros else ""
    return EbayError(f"eBay respondió con el código {estado}{detalle}", numeros)


class ClienteEbay:
    def __init__(
        self,
        credenciales: Credenciales,
        *,
        zip_casillero: str,
        almacen: AlmacenToken,
        antes_de_llamar: AntesDeLlamar,
        transporte: TransporteApi = transporte_api_real,
        reloj: Reloj | None = None,
        dormir: Dormir = time.sleep,
    ) -> None:
        self._credenciales = credenciales
        self._almacen = almacen
        self._antes_de_llamar = antes_de_llamar
        self._transporte = transporte
        self._reloj = reloj
        self._dormir = dormir
        ubicacion = quote(f"country=US,zip={zip_casillero}", safe="")
        self._contexto = f"contextualLocation={ubicacion}"

    def consultar(
        self, ruta: str, parametros: Mapping[str, str], *, grupo: str = "browse"
    ) -> dict[str, object]:
        """Un GET a la API, con token, encabezados, contador y reintentos."""
        if not ruta.startswith(_RUTAS_PERMITIDAS):
            raise ValueError(f"ruta de eBay no permitida: {ruta}")
        url = f"{URL_BASE}{ruta}"
        if parametros:
            url = f"{url}?{urlencode(parametros)}"
        respuesta = self._con_reintentos(url, grupo)
        if respuesta.estado == 401:  # el token pudo morir antes de tiempo: uno nuevo, una vez
            self._almacen.borrar()
            respuesta = self._con_reintentos(url, grupo)
        if respuesta.estado != 200:
            raise _rechazo(respuesta)
        return _leer_json(respuesta)

    def _con_reintentos(self, url: str, grupo: str) -> RespuestaCruda:
        espera = ESPERA_INICIAL_S
        for intento in range(REINTENTOS + 1):
            ultimo = intento == REINTENTOS
            encabezados = {
                "Authorization": f"Bearer {self._token()}",
                "Accept": "application/json",
                "X-EBAY-C-MARKETPLACE-ID": MERCADO,
                "X-EBAY-C-ENDUSERCTX": self._contexto,
            }
            self._antes_de_llamar(grupo)
            try:
                respuesta = self._enviar("GET", url, encabezados, None)
            except ErrorDeRedError:
                if ultimo:
                    raise
            else:
                if respuesta.estado < 500 or ultimo:
                    return respuesta
            self._dormir(espera)
            espera *= 2
        raise AssertionError("inalcanzable")  # pragma: no cover

    def _enviar(
        self, metodo: str, url: str, encabezados: Mapping[str, str], cuerpo: bytes | None
    ) -> RespuestaCruda:
        try:
            return self._transporte(
                metodo, url, encabezados, cuerpo, TIEMPO_LIMITE_S, TAMANO_MAXIMO
            )
        except LinkNoPermitidoError as error:
            raise ConexionBloqueadaError(
                "La conexión con eBay apunta a este computador o a la red local (VPN o DNS)"
            ) from error

    def _token(self) -> str:
        huella = self._credenciales.huella()
        ahora = ahora_utc(self._reloj)
        guardado = self._almacen.leer(huella)
        if guardado is not None and guardado.vence - MARGEN_DEL_TOKEN > ahora:
            return guardado.valor
        par = f"{self._credenciales.client_id}:{self._credenciales.client_secret}"
        encabezados = {
            "Authorization": f"Basic {base64.b64encode(par.encode()).decode()}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        cuerpo = urlencode({"grant_type": "client_credentials", "scope": PERMISO}).encode()
        respuesta = self._enviar("POST", f"{URL_BASE}{RUTA_TOKEN}", encabezados, cuerpo)
        if respuesta.estado in (400, 401):
            raise LlavesRechazadasError(f"eBay no aceptó las llaves (código {respuesta.estado})")
        if respuesta.estado != 200:
            raise _rechazo(respuesta)
        datos = _leer_json(respuesta)
        valor, dura = datos.get("access_token"), datos.get("expires_in")
        if not isinstance(valor, str) or not valor or not isinstance(dura, int) or dura <= 0:
            raise RespuestaEbayInvalidaError("eBay no devolvió un token válido")
        self._almacen.guardar(huella, Token(valor, ahora + timedelta(seconds=dura)))
        return valor


# --- Versión simulada (pruebas y modo demostración) -------------------------------------


def transporte_simulado(resultado: Mapping[str, object] | None = None) -> TransporteApi:
    """Responde como eBay, sin internet: un token y, a toda consulta, `resultado`."""
    consulta = json.dumps(dict(resultado or {"total": 0})).encode()
    entrada = json.dumps({"access_token": "simulado", "expires_in": 7200}).encode()  # nosec B105

    def transporte(
        metodo: str,
        url: str,
        encabezados: Mapping[str, str],
        cuerpo: bytes | None,
        timeout_s: float,
        max_bytes: int,
    ) -> RespuestaCruda:
        del metodo, encabezados, cuerpo, timeout_s, max_bytes
        return RespuestaCruda(200, {}, entrada if url.endswith(RUTA_TOKEN) else consulta)

    return transporte
