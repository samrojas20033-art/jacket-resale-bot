"""El detalle de un anuncio (`getItem`), sus variaciones y la lectura por el número clásico.

La descripción llega en HTML: aquí se vuelve texto plano, sirve para sacar la medida y no se
guarda (podría traer datos del vendedor). De la referencia de un grupo solo se usa su número:
nunca se visita la dirección que venga en una respuesta.

Confirmado con eBay real (2026-12-04): un número con variaciones sin decir cuál devuelve sus tallas.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from integraciones.ebay import ClienteEbay, EbayError, RespuestaEbayInvalidaError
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
    trae_precio,
)
from nucleo.dinero import CentavosUSD
from nucleo.enlaces_ebay import LinkEbay
from nucleo.fechas import Reloj, ahora_utc
from nucleo.filtros import CondicionAnuncio
from nucleo.ofertas import TipoAnuncio

RUTA_ANUNCIO = "/buy/browse/v1/item/"
RUTA_GRUPO = "/buy/browse/v1/item/get_items_by_item_group"
RUTA_CLASICO = "/buy/browse/v1/item/get_item_by_legacy_id"
_ERROR_TIENE_VARIACIONES = 11006
_MAXIMO_FOTOS = 24
_MAXIMO_ASPECTOS = 60
_LARGO_ASPECTO = 120
_LARGO_HTML = 200_000
_LARGO_DESCRIPCION = 8000
ID_ANUNCIO = re.compile(r"v1\|[0-9]{1,20}\|[0-9]{1,20}")


class AnuncioIlegibleError(RespuestaEbayInvalidaError):
    """El anuncio llegó sin algo que siempre trae: no es lo mismo que uno que no sirve."""


@dataclass(frozen=True, slots=True)
class Detalle:
    id_externo: str
    titulo: str
    condicion: CondicionAnuncio
    precio: CentavosUSD
    envio: CentavosUSD | None
    tipo: TipoAnuncio
    url: str
    positivas: Decimal | None
    calificaciones: int | None
    aspectos: Mapping[str, str]
    descripcion: str
    fotos: tuple[str, ...]
    cierra: datetime | None
    disponible: bool


@dataclass(frozen=True, slots=True)
class Lectura:
    """Los datos de un anuncio que pueden cambiar después de guardado."""

    titulo: str
    condicion: CondicionAnuncio | None  # nada: pasó a una condición que no se busca
    aspectos: Mapping[str, str]
    descripcion: str  # vacía: eBay no la mandó esta vez


class _Texto(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.partes: list[str] = []
        self._callado = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag in ("script", "style"):
            self._callado += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._callado:
            self._callado -= 1

    def handle_data(self, data: str) -> None:
        if not self._callado:
            self.partes.append(data)


def _plano(valor: object) -> str:
    lector = _Texto()
    lector.feed(texto(valor)[:_LARGO_HTML])
    lector.close()
    return " ".join(" ".join(lector.partes).split())[:_LARGO_DESCRIPCION]


def _aspectos(datos: Mapping[str, object]) -> dict[str, str]:
    hallados: dict[str, str] = {}
    for aspecto in map(mapa, lista(datos.get("localizedAspects"))[:_MAXIMO_ASPECTOS]):
        nombre = texto(aspecto.get("name"))[:_LARGO_ASPECTO]
        valor = texto(aspecto.get("value"))[:_LARGO_ASPECTO]
        if nombre and valor:
            hallados.setdefault(nombre, valor)
    for nombre, campo in (("Brand", "brand"), ("Size", "size"), ("Color", "color")):
        if valor := texto(datos.get(campo))[:_LARGO_ASPECTO]:
            hallados.setdefault(nombre, valor)
    return hallados


def fotos_del_anuncio(datos: Mapping[str, object]) -> tuple[str, ...]:
    imagenes = [datos.get("image"), *lista(datos.get("additionalImages"))]
    urls = (enlace(mapa(i).get("imageUrl")) for i in imagenes)
    return tuple(dict.fromkeys(u for u in urls if u))[:_MAXIMO_FOTOS]


def esta_disponible(datos: Mapping[str, object], cierra: datetime | None, ahora: datetime) -> bool:
    if cierra is not None and cierra <= ahora:
        return False
    estados = [
        texto(mapa(e).get("estimatedAvailabilityStatus"))
        for e in lista(datos.get("estimatedAvailabilities"))
    ]
    return not estados or any(e != "OUT_OF_STOCK" for e in estados)


def _descripcion(datos: Mapping[str, object]) -> str:
    return _plano(datos.get("description") or datos.get("shortDescription"))


def leer_datos(datos: Mapping[str, object]) -> Lectura | None:
    """Nada si no vienen al menos el título y la condición."""
    nombre = titulo(datos.get("title"))
    condicion = texto(datos.get("conditionId"))
    if not nombre or not condicion:
        return None
    return Lectura(nombre, CONDICIONES.get(condicion), _aspectos(datos), _descripcion(datos))


def interpretar(datos: Mapping[str, object], ahora: datetime) -> Detalle | None:
    """Nada si el anuncio no sirve (condición que no se busca, precio en otra moneda). Si le
    falta el link, la condición, el tipo de venta o el precio, es ilegible."""
    identificador = texto(datos.get("itemId"))
    nombre = titulo(datos.get("title"))
    if not ID_ANUNCIO.fullmatch(identificador) or not nombre:
        raise RespuestaEbayInvalidaError("eBay respondió el anuncio con otra forma")
    url = enlace(datos.get("itemWebUrl"))
    numero_de_condicion = texto(datos.get("conditionId"))
    tipo = tipo_de_compra(lista(datos.get("buyingOptions")))
    if url is None or not numero_de_condicion or tipo is None or not trae_precio(datos, tipo):
        raise AnuncioIlegibleError("eBay no informó el precio o los datos de un anuncio")
    condicion = CONDICIONES.get(numero_de_condicion)
    cuanto = precio(datos, tipo)
    if condicion is None or cuanto is None:
        return None
    positivas, calificaciones = reputacion(datos)
    cierra = fecha(datos.get("itemEndDate"))
    return Detalle(
        id_externo=identificador,
        titulo=nombre,
        condicion=condicion,
        precio=cuanto,
        envio=envio_mas_barato(datos),
        tipo=tipo,
        url=url,
        positivas=positivas,
        calificaciones=calificaciones,
        aspectos=_aspectos(datos),
        descripcion=_descripcion(datos),
        fotos=fotos_del_anuncio(datos),
        cierra=cierra,
        disponible=esta_disponible(datos, cierra, ahora),
    )


def leer(cliente: ClienteEbay, identificador: str, *, reloj: Reloj | None = None) -> Detalle | None:
    if not ID_ANUNCIO.fullmatch(identificador):
        raise RespuestaEbayInvalidaError("el número del anuncio de eBay no es válido")
    datos = cliente.consultar(f"{RUTA_ANUNCIO}{quote(identificador, safe='')}", {})
    return interpretar(datos, ahora_utc(reloj))


def _numero_de_grupo(referencia: str) -> str:
    try:
        consulta = parse_qs(urlsplit(referencia).query)
    except ValueError:
        consulta = {}
    numero = consulta.get("item_group_id", [""])[0]
    if not re.fullmatch(r"[0-9]{1,20}", numero):
        raise RespuestaEbayInvalidaError("eBay no dijo cuál es el grupo de tallas del anuncio")
    return numero


def _grupo(cliente: ClienteEbay, numero: str, ahora: datetime) -> tuple[Detalle, ...]:
    datos = cliente.consultar(RUTA_GRUPO, {"item_group_id": numero})
    crudos: list[dict[str, Any]] = [mapa(i) for i in lista(datos.get("items"))]
    if not crudos:
        raise RespuestaEbayInvalidaError("eBay respondió las tallas del anuncio con otra forma")
    comunes: dict[str, str] = {}
    for comun in map(mapa, lista(datos.get("commonDescriptions"))):
        descripcion = _plano(comun.get("description"))
        for identificador in lista(comun.get("itemIds")):
            comunes[texto(identificador)] = descripcion
    variaciones: list[Detalle] = []
    ilegible: AnuncioIlegibleError | None = None
    legibles = 0
    for crudo in crudos:
        try:
            leido = interpretar(crudo, ahora)
        except AnuncioIlegibleError as error:
            ilegible = error
            continue
        legibles += 1
        if leido is None:
            continue
        if not leido.descripcion:
            leido = replace(leido, descripcion=comunes.get(leido.id_externo, ""))
        variaciones.append(leido)
    if ilegible is not None and not legibles:  # una talla mala no tapa a las demás
        raise ilegible
    return tuple(variaciones)


def leer_grupo(
    cliente: ClienteEbay, referencia: str, *, reloj: Reloj | None = None
) -> tuple[Detalle, ...]:
    """Las variaciones de un anuncio, a partir de su `itemGroupHref`."""
    return _grupo(cliente, _numero_de_grupo(referencia), ahora_utc(reloj))


def leer_por_link(
    cliente: ClienteEbay, link: LinkEbay, *, reloj: Reloj | None = None
) -> tuple[Detalle, ...]:
    """El anuncio de un link. Si tiene variaciones y el link no dice cuál, vienen todas."""
    consulta = {"legacy_item_id": link.numero}
    if link.variacion:
        consulta["legacy_variation_id"] = link.variacion
    try:
        datos = cliente.consultar(RUTA_CLASICO, consulta)
    except EbayError as error:
        if _ERROR_TIENE_VARIACIONES not in error.numeros:
            raise
        return _grupo(cliente, link.numero, ahora_utc(reloj))
    leido = interpretar(datos, ahora_utc(reloj))
    return () if leido is None else (leido,)
