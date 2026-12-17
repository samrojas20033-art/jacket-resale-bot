"""Consultas a una tienda: con nombre honesto y máximo una solicitud cada 5 segundos por sitio.

Cada solicitud cuenta, también las de una redirección. Si el sitio dice que no, no se insiste.
Las pruebas y la demostración usan `transporte_simulado`: nunca salen a internet.
"""

import time
from collections.abc import Callable
from urllib.parse import urlsplit

from integraciones import red

PAUSA_POR_SITIO_S = 5.0

Reloj = Callable[[], float]


def agente_con_contacto(correo: str) -> str:
    return f"{red.AGENTE} (+mailto:{correo})"


def transporte_de_tienda(
    correo: str, api: red.TransporteApi = red.transporte_api_real
) -> red.Transporte:
    """GET por `https` que dice quién es y cómo escribirle."""

    def pedir(url: str, timeout_s: float, max_bytes: int) -> red.RespuestaCruda:
        encabezados = {
            "User-Agent": agente_con_contacto(correo),
            "Accept": "text/html,application/json;q=0.9,text/plain;q=0.8",
        }
        return api("GET", url, encabezados, None, timeout_s, max_bytes)

    return pedir


def con_ritmo(
    transporte: red.Transporte,
    *,
    reloj: Reloj = time.monotonic,
    dormir: red.Dormir = time.sleep,
) -> red.Transporte:
    """El mismo transporte, esperando lo que falte desde la última solicitud a ese sitio.
    `www.tienda.com` y `tienda.com` son el mismo sitio."""
    ultima: dict[str, float] = {}

    def pedir(url: str, timeout_s: float, max_bytes: int) -> red.RespuestaCruda:
        sitio = (urlsplit(url).hostname or "").removeprefix("www.")
        if sitio in ultima:
            falta = ultima[sitio] + PAUSA_POR_SITIO_S - reloj()
            if falta > 0:
                dormir(falta)
        try:
            return transporte(url, timeout_s, max_bytes)
        finally:
            ultima[sitio] = reloj()

    return pedir


def transporte_simulado(url: str, timeout_s: float, max_bytes: int) -> red.RespuestaCruda:
    """Una tienda inventada que deja leer sus productos."""
    del timeout_s, max_bytes
    ruta = urlsplit(url).path
    if ruta == "/robots.txt":
        return red.RespuestaCruda(200, {}, b"User-agent: *\nDisallow: /cart\n")
    if ruta == "/products.json":
        return red.RespuestaCruda(200, {}, b'{"products": []}')
    if ruta == "/agents.md":
        return red.RespuestaCruda(404, {}, b"")
    terminos = "<p>" + "These terms govern your purchases in our store. " * 40 + "</p>"
    return red.RespuestaCruda(200, {}, terminos.encode("utf-8"))
