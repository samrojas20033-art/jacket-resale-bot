"""Lectura prudente de lo que responde eBay: todo es texto de afuera."""

from collections.abc import Collection, Mapping
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, cast

from nucleo.dinero import CentavosUSD
from nucleo.fechas import a_utc
from nucleo.filtros import CondicionAnuncio
from nucleo.ofertas import TipoAnuncio

CONDICIONES: Mapping[str, CondicionAnuncio] = {
    "1000": "nueva_con_etiquetas",
    "1500": "nueva_sin_etiquetas",
    "2990": "usada",
    "3000": "usada",
}
LARGO_TITULO = 200
LARGO_URL = 2000


def mapa(valor: object) -> dict[str, Any]:
    return cast("dict[str, Any]", valor) if isinstance(valor, dict) else {}


def lista(valor: object) -> list[Any]:
    return cast("list[Any]", valor) if isinstance(valor, list) else []


def texto(valor: object) -> str:
    return valor.strip() if isinstance(valor, str) else ""


def titulo(valor: object) -> str:
    return " ".join(texto(valor).split())[:LARGO_TITULO]


def enlace(valor: object) -> str | None:
    url = texto(valor)
    return url if url.startswith("https://") and len(url) <= LARGO_URL else None


def numero(valor: object) -> Decimal | None:
    if not isinstance(valor, str):
        return None
    try:
        leido = Decimal(valor.strip())
    except InvalidOperation:
        return None
    return leido if leido.is_finite() and 0 <= leido < 10**9 else None


def dolares(valor: object) -> CentavosUSD | None:
    datos = mapa(valor)
    cuanto = numero(datos.get("value"))
    if cuanto is None or datos.get("currency") != "USD":
        return None
    return CentavosUSD(int((cuanto * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)))


def fecha(valor: object) -> datetime | None:
    try:
        return a_utc(datetime.fromisoformat(texto(valor)))
    except ValueError:
        return None


def tipo_de_compra(opciones: Collection[object]) -> TipoAnuncio | None:
    """Una subasta que además admite ofertas es subasta: no trae precio fijo."""
    if "FIXED_PRICE" in opciones:
        return "mejor_oferta" if "BEST_OFFER" in opciones else "comprar_ahora"
    if "AUCTION" in opciones:
        return "subasta"
    return "mejor_oferta" if "BEST_OFFER" in opciones else None


def _campo_del_precio(tipo: TipoAnuncio) -> str:
    return "currentBidPrice" if tipo == "subasta" else "price"


def trae_precio(datos: Mapping[str, object], tipo: TipoAnuncio) -> bool:
    """Si viene un número, aunque sea en otra moneda."""
    return numero(mapa(datos.get(_campo_del_precio(tipo))).get("value")) is not None


def precio(datos: Mapping[str, object], tipo: TipoAnuncio) -> CentavosUSD | None:
    """En una subasta sin precio fijo, la puja actual."""
    cuanto = dolares(datos.get(_campo_del_precio(tipo)))
    return cuanto if cuanto is not None and cuanto.valor > 0 else None


def envio_mas_barato(datos: Mapping[str, object]) -> CentavosUSD | None:
    """Nada si eBay no informó el costo."""
    costos = [
        costo
        for opcion in lista(datos.get("shippingOptions"))
        if (costo := dolares(mapa(opcion).get("shippingCost"))) is not None
    ]
    return min(costos) if costos else None


def reputacion(datos: Mapping[str, object]) -> tuple[Decimal | None, int | None]:
    """Del vendedor solo se lee esto: nunca su nombre de usuario."""
    vendedor = mapa(datos.get("seller"))
    calificaciones = vendedor.get("feedbackScore")
    return (
        numero(vendedor.get("feedbackPercentage")),
        calificaciones if type(calificaciones) is int else None,
    )
