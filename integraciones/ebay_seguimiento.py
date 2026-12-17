"""Cómo sigue un anuncio ya guardado: si está activo y a qué precio.

`getItems` revisa hasta 20 por llamada, pero eBay lo reserva para socios elegidos («Inventory
Discovery and Refresh Guide»): quien use esto debe tener el respaldo de `getItem`, uno por uno.

Con eBay real (2026-12-04) `getItems` responde 403 a esta cuenta: se usa el respaldo. La forma de
su respuesta sigue sin confirmar.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from urllib.parse import quote

from integraciones.ebay import ClienteEbay, RespuestaEbayInvalidaError
from integraciones.ebay_datos import (
    enlace,
    envio_mas_barato,
    fecha,
    lista,
    mapa,
    precio,
    reputacion,
    texto,
    tipo_de_compra,
)
from integraciones.ebay_detalle import (
    ID_ANUNCIO,
    RUTA_ANUNCIO,
    Lectura,
    esta_disponible,
    fotos_del_anuncio,
    leer_datos,
)
from nucleo.dinero import CentavosUSD
from nucleo.fechas import Reloj, ahora_utc
from nucleo.ofertas import TipoAnuncio

RUTA_LOTE = "/buy/browse/v1/item/"  # con `item_ids`
POR_LOTE = 20
GRUPO_DEL_LOTE = "getitems"  # eBay cuenta su límite aparte


@dataclass(frozen=True, slots=True)
class Activo:
    lectura: Lectura
    precio: CentavosUSD
    tipo: TipoAnuncio
    envio: CentavosUSD | None  # nada: eBay no lo informó esta vez
    url: str | None
    cierra: datetime | None
    positivas: Decimal | None
    calificaciones: int | None
    fotos: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Terminado:
    pass


Estado = Activo | Terminado


def interpretar_estado(datos: Mapping[str, object], ahora: datetime) -> Estado | None:
    """Nada si el anuncio sigue ahí pero no se entienden sus datos o su precio."""
    cierra = fecha(datos.get("itemEndDate"))
    if not esta_disponible(datos, cierra, ahora):
        return Terminado()
    tipo = tipo_de_compra(lista(datos.get("buyingOptions")))
    cuanto = None if tipo is None else precio(datos, tipo)
    lectura = leer_datos(datos)
    if lectura is None or tipo is None or cuanto is None:
        return None
    positivas, calificaciones = reputacion(datos)
    return Activo(
        lectura=lectura,
        precio=cuanto,
        tipo=tipo,
        envio=envio_mas_barato(datos),
        url=enlace(datos.get("itemWebUrl")),
        cierra=cierra,
        positivas=positivas,
        calificaciones=calificaciones,
        fotos=fotos_del_anuncio(datos),
    )


def _revisar_numero(identificador: str) -> str:
    if not ID_ANUNCIO.fullmatch(identificador):
        raise RespuestaEbayInvalidaError("el número del anuncio de eBay no es válido")
    return identificador


def leer_uno(
    cliente: ClienteEbay, identificador: str, *, reloj: Reloj | None = None
) -> Estado | None:
    """Con `getItem`. Un anuncio que ya no existe lanza `NoExisteError`."""
    numero = _revisar_numero(identificador)
    datos = cliente.consultar(f"{RUTA_ANUNCIO}{quote(numero, safe='')}", {})
    if texto(datos.get("itemId")) != numero:
        raise RespuestaEbayInvalidaError("eBay respondió el anuncio con otra forma")
    return interpretar_estado(datos, ahora_utc(reloj))


def leer_lote(
    cliente: ClienteEbay, identificadores: Sequence[str], *, reloj: Reloj | None = None
) -> dict[str, Estado]:
    """Solo trae lo que se entiende: lo que falte hay que confirmarlo con `leer_uno`."""
    if len(identificadores) > POR_LOTE:
        raise ValueError(f"getItems admite hasta {POR_LOTE} anuncios")
    pedidos = [_revisar_numero(i) for i in identificadores]
    datos = cliente.consultar(RUTA_LOTE, {"item_ids": ",".join(pedidos)}, grupo=GRUPO_DEL_LOTE)
    ahora = ahora_utc(reloj)
    leidos: dict[str, Estado] = {}
    for crudo in map(mapa, lista(datos.get("items"))):
        identificador = texto(crudo.get("itemId"))
        estado = interpretar_estado(crudo, ahora)
        # Un activo sin sus aspectos vino recortado: no alcanza para darlo por revisado.
        if isinstance(estado, Activo) and "localizedAspects" not in crudo:
            continue
        if identificador in pedidos and estado is not None:
            leidos[identificador] = estado
    return leidos
