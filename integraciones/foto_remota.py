"""Baja la foto principal de un link de otra tienda (nunca de eBay: docs/fase3_ajustes.md).

Una sola consulta por intento, solo `https` y a un servidor público: `integraciones.red` revisa la
dirección a la que apunta el nombre, en cada redirección, y fija la conexión a la ya revisada.
Aquí solo se traen los bytes; quien los guarde debe comprobar que sean una foto.
"""

from urllib.parse import urlsplit

from integraciones.red import (
    ErrorDeRedError,
    LinkNoPermitidoError,
    Resolver,
    RespuestaCruda,
    Transporte,
    obtener,
    resolver_real,
    transporte_imagen_real,
)

TAMANO_MAXIMO = 8 * 1024 * 1024


class FotoNoDisponibleError(Exception):
    """Insistir no sirve. El mensaje lo escribe el bot y se puede mostrar."""


def _es_https(url: str) -> bool:
    return url.strip().lower().startswith("https://") and bool(urlsplit(url.strip()).netloc)


def descargar(
    url: str,
    *,
    transporte: Transporte = transporte_imagen_real,
    resolver: Resolver = resolver_real,
) -> bytes:
    """Los bytes de la foto. `FotoNoDisponibleError` si no se puede ni se debe reintentar y
    `ErrorDeRedError` si fue la conexión o el servidor de la tienda."""
    if not _es_https(url):
        raise FotoNoDisponibleError("el link de la foto no es seguro")

    def solo_https(destino: str, timeout_s: float, max_bytes: int) -> RespuestaCruda:
        if not _es_https(destino):  # también el destino de una redirección
            raise LinkNoPermitidoError("La foto manda a una dirección sin https")
        return transporte(destino, timeout_s, max_bytes)

    try:
        respuesta = obtener(
            url,
            transporte=solo_https,
            resolver=resolver,
            timeout_s=15.0,
            max_bytes=TAMANO_MAXIMO + 1,  # uno de más: así se sabe que no llegó cortada
            reintentos=0,
        )
    except LinkNoPermitidoError as error:
        raise FotoNoDisponibleError("el link de la foto no es seguro") from error
    if respuesta.estado >= 500:
        raise ErrorDeRedError("La tienda no respondió bien")
    if respuesta.estado != 200:
        raise FotoNoDisponibleError("la tienda no deja bajar la foto")
    if len(respuesta.cuerpo) > TAMANO_MAXIMO:
        raise FotoNoDisponibleError("la foto pesa demasiado")
    return respuesta.cuerpo


# --- Versión simulada (pruebas) -----------------------------------------------------------------


def transporte_simulado(cuerpo: bytes, estado: int = 200) -> Transporte:
    """Un transporte que responde siempre con estos bytes, sin internet."""

    def transporte(url: str, timeout_s: float, max_bytes: int) -> RespuestaCruda:
        del url, timeout_s
        return RespuestaCruda(estado, {"Content-Type": "image/jpeg"}, cuerpo[:max_bytes])

    return transporte
