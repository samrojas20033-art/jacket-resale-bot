"""La búsqueda de eBay: categoría (Taxonomy API), nombre de la marca y resultados.

Todo lo que llega es texto de afuera: cada anuncio se valida y el que venga raro se salta. Si la
respuesta entera cambia de forma, se avisa en vez de devolver una lista vacía.
Del vendedor solo se lee su reputación: nunca su nombre de usuario.

Confirmado con eBay real (2026-12-04): la categoría, los nombres de las marcas y que un anuncio de
solo recogida trae recogida y ningún envío. El envío calculado no viene en la búsqueda, sí en el
detalle.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from integraciones.ebay import RUTA_BUSQUEDA, ClienteEbay, RespuestaEbayInvalidaError
from integraciones.ebay_datos import (
    CONDICIONES,
    enlace,
    envio_mas_barato,
    fecha,
    lista,
    mapa,
    precio,
    reputacion,
    texto,
    tipo_de_compra,
    titulo,
)
from nucleo.dinero import CentavosUSD
from nucleo.filtros import CondicionAnuncio
from nucleo.marcas import normalizar_nombre
from nucleo.ofertas import TipoAnuncio

RUTA_ARBOL = "/commerce/taxonomy/v1/get_default_category_tree_id"
RUTA_SUGERENCIAS = "/commerce/taxonomy/v1/category_tree/{arbol}/get_category_suggestions"
GRUPO_TAXONOMIA = "taxonomy"  # eBay cuenta su límite aparte
RESULTADOS_POR_CONSULTA = 200

_GENEROS: Mapping[str, tuple[str, str]] = {
    "hombre": ("men's coats and jackets", "men"),
    "mujer": ("women's coats and jackets", "women"),
}


@dataclass(frozen=True, slots=True)
class Resumen:
    """Un resultado de búsqueda (el detalle completo se pide aparte)."""

    id_externo: str
    titulo: str
    condicion: CondicionAnuncio
    precio: CentavosUSD  # en una subasta sin precio fijo, la puja actual
    envio: CentavosUSD | None  # nada: eBay no lo informó
    tipo: TipoAnuncio
    url: str
    positivas: Decimal | None
    calificaciones: int | None
    grupo: str | None  # `itemGroupHref`: anuncio con variaciones
    solo_recogida: bool
    cierra: datetime | None


@dataclass(frozen=True, slots=True)
class Pagina:
    """Lo que contestó una consulta: lo que se entendió y lo que no."""

    resumenes: tuple[Resumen, ...]
    ilegibles: tuple[str, ...]  # el número de cada uno; vacío si ni eso venía


def _resumen(datos: dict[str, Any]) -> Resumen | None:
    identificador = texto(datos.get("itemId"))
    nombre = titulo(datos.get("title"))
    url = enlace(datos.get("itemWebUrl"))
    condicion = CONDICIONES.get(texto(datos.get("conditionId")))
    tipo = tipo_de_compra(lista(datos.get("buyingOptions")))
    if not identificador or not nombre or url is None or condicion is None or tipo is None:
        return None
    cuanto = precio(datos, tipo)
    if cuanto is None:
        return None
    positivas, calificaciones = reputacion(datos)
    return Resumen(
        id_externo=identificador,
        titulo=nombre,
        condicion=condicion,
        precio=cuanto,
        envio=envio_mas_barato(datos),
        tipo=tipo,
        url=url,
        positivas=positivas,
        calificaciones=calificaciones,
        grupo=texto(datos.get("itemGroupHref")) or None,
        solo_recogida=bool(lista(datos.get("pickupOptions")))
        and not lista(datos.get("shippingOptions")),
        cierra=fecha(datos.get("itemEndDate")),
    )


def leer_pagina(datos: Mapping[str, object]) -> Pagina:
    total = datos.get("total")
    if type(total) is not int:
        raise RespuestaEbayInvalidaError("eBay respondió la búsqueda con otra forma")
    crudos = [mapa(a) for a in lista(datos.get("itemSummaries"))]
    if total > 0 and not any(texto(a.get("itemId")) and texto(a.get("title")) for a in crudos):
        raise RespuestaEbayInvalidaError("eBay respondió la búsqueda con otra forma")
    leidos = [(a, _resumen(a)) for a in crudos]
    return Pagina(
        tuple(r for _, r in leidos if r is not None),
        tuple(texto(a.get("itemId")) for a, r in leidos if r is None),
    )


def leer_resumenes(datos: Mapping[str, object]) -> tuple[Resumen, ...]:
    return leer_pagina(datos).resumenes


# --- Categoría y marca ---------------------------------------------------------------------


def _palabras(valor: object) -> set[str]:
    return set(re.findall(r"[a-z]+", texto(valor).casefold()))


def categoria_de_chaquetas(cliente: ClienteEbay, genero: str) -> str:
    """El número de la categoría de abrigos y chaquetas, preguntándoselo a eBay."""
    consulta, persona = _GENEROS[genero]
    arbol = texto(
        cliente.consultar(RUTA_ARBOL, {"marketplace_id": "EBAY_US"}, grupo=GRUPO_TAXONOMIA).get(
            "categoryTreeId"
        )
    )
    if not arbol.isdigit():
        raise RespuestaEbayInvalidaError("eBay no dijo cuál es su árbol de categorías")
    datos = cliente.consultar(
        RUTA_SUGERENCIAS.format(arbol=arbol), {"q": consulta}, grupo=GRUPO_TAXONOMIA
    )
    for sugerencia in map(mapa, lista(datos.get("categorySuggestions"))):
        categoria = mapa(sugerencia.get("category"))
        arriba: set[str] = set()
        for nodo in lista(sugerencia.get("categoryTreeNodeAncestors")):
            arriba |= _palabras(mapa(nodo).get("categoryName"))
        numero = texto(categoria.get("categoryId"))
        if (
            numero.isdigit()
            and {"coats", "jackets"} <= _palabras(categoria.get("categoryName"))
            and persona in arriba
            and "clothing" in arriba
            and not arriba & {"kids", "boys", "girls", "baby"}
        ):
            return numero
    raise RespuestaEbayInvalidaError(f"eBay no mostró la categoría de chaquetas para {genero}")


def nombre_de_marca(cliente: ClienteEbay, categoria: str, nombres: Sequence[str]) -> str | None:
    """El nombre exacto con el que eBay filtra la marca; nada si no la muestra."""
    datos = cliente.consultar(
        RUTA_BUSQUEDA,
        {
            "q": nombres[0],
            "category_ids": categoria,
            "fieldgroups": "ASPECT_REFINEMENTS",
            "limit": "1",
        },
    )
    buscados = {normalizar_nombre(n) for n in nombres if n}
    halladas: list[tuple[int, str]] = []
    for aspecto in map(mapa, lista(mapa(datos.get("refinement")).get("aspectDistributions"))):
        if aspecto.get("localizedAspectName") != "Brand":
            continue
        for valor in map(mapa, lista(aspecto.get("aspectValueDistributions"))):
            nombre = texto(valor.get("localizedAspectValue"))
            cuantos = valor.get("matchCount")
            if nombre and normalizar_nombre(nombre) in buscados:
                halladas.append((cuantos if type(cuantos) is int else 0, nombre))
    return max(halladas)[1] if halladas else None


# --- Resultados ----------------------------------------------------------------------------


def buscar(
    cliente: ClienteEbay,
    *,
    categoria: str,
    marca: str,
    condiciones: Sequence[str],
    opciones: Sequence[str],
    precio_hasta: CentavosUSD | None = None,
) -> Pagina:
    """Una página de resultados de una sola categoría, los recién publicados primero."""
    filtros = [
        f"buyingOptions:{{{'|'.join(opciones)}}}",
        f"conditionIds:{{{'|'.join(condiciones)}}}",
        "itemLocationCountry:US",
        "deliveryCountry:US",
    ]
    if precio_hasta is not None:
        dolares, centavos = divmod(precio_hasta.valor, 100)
        filtros += [f"price:[..{dolares}.{centavos:02d}]", "priceCurrency:USD"]
    else:
        filtros.append("priceCurrency:USD")
    escapada = re.sub(r"([\\|{}])", r"\\\1", marca)
    datos = cliente.consultar(
        RUTA_BUSQUEDA,
        {
            "category_ids": categoria,
            "aspect_filter": f"categoryId:{categoria},Brand:{{{escapada}}}",
            "filter": ",".join(filtros),
            "sort": "newlyListed",
            "limit": str(RESULTADOS_POR_CONSULTA),
        },
    )
    return leer_pagina(datos)
