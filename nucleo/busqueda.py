"""Qué se le pide a la plataforma: el tope de precio de cada marca y las condiciones.

El tope de una marca es el precio máximo calculado con envío 0, con el peso de su tipo más liviano
y con su precio de venta más alto entre las condiciones que se buscan. Un tipo con precio de venta
propio se calcula con ese precio y su peso, y manda el tope más alto. El tope manual (opcional)
es el máximo en pesos del precio del artículo: solo puede bajar el automático.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal

from nucleo.candidatas import venta_esperada
from nucleo.costos import ParametrosCosto, TopesBusqueda, tope_busqueda
from nucleo.dinero import CentavosUSD, Pesos, redondear_peso
from nucleo.marcas import Marca, excluida_por_precio_bajo

# Condiciones de eBay. Nunca 3010 ("Pre-owned - Fair") ni artículos para partes.
NUEVAS = ("1000", "1500")  # con y sin etiquetas
USADA_EXCELENTE = "2990"
USADA_BUENA = "3000"

_CIEN = Decimal(100)
# La tarea despierta cada hora y la búsqueda anterior termina un rato después de su turno.
_GRACIA = timedelta(minutes=30)


def toca_buscar(termino: datetime | None, ahora: datetime, *, cada_horas: int) -> bool:
    """¿Ya pasaron las horas desde que terminó la búsqueda anterior? Sin anterior, toca."""
    return termino is None or ahora - termino >= timedelta(hours=cada_horas) - _GRACIA


def repartir[T](prioritarios: Sequence[T], demas: Sequence[T], parte_pct: int) -> list[T]:
    """Mezcla las dos listas para que, en cualquier punto donde se corte y mientras queden de
    ambas, `parte_pct` de cada 100 sean prioritarios (hacia arriba). Cuando una se acaba, sigue
    la otra."""
    mezcla: list[T] = []
    i = j = 0
    while i < len(prioritarios) or j < len(demas):
        toca = i * 100 < parte_pct * (len(mezcla) + 1)
        if i < len(prioritarios) and (toca or j >= len(demas)):
            mezcla.append(prioritarios[i])
            i += 1
        else:
            mezcla.append(demas[j])
            j += 1
    return mezcla


def ids_de_condicion(*, incluir_nuevas: bool, incluir_buenas: bool) -> tuple[str, ...]:
    ids = [*NUEVAS] if incluir_nuevas else []
    ids.append(USADA_EXCELENTE)
    if incluir_buenas:
        ids.append(USADA_BUENA)
    return tuple(ids)


def topes_de_marca(
    marca: Marca,
    pesos: Mapping[str, Decimal],
    ajustes: Sequence[Decimal],
    costos: ParametrosCosto,
    oferta_inicial: Decimal,
    *,
    venta_minima: Pesos,
    tope_manual: Pesos | None = None,
) -> TopesBusqueda | None:
    """Nada si la marca no tiene precio, no llega a la venta mínima o ningún precio cabe."""
    if marca.precio_inicial is None or not ajustes:
        return None
    liviano = min([pesos[t] for t in marca.tipos if t in pesos] or list(pesos.values()))
    casos = [(marca.precio_inicial, liviano)]
    casos += [(precio, pesos[tipo]) for tipo, precio in marca.precios_por_tipo if tipo in pesos]
    posibles: list[TopesBusqueda] = []
    for precio, libras in casos:
        venta = max(venta_esperada(precio, a) for a in ajustes)
        if not excluida_por_precio_bajo(venta, venta_minima):
            posibles.append(tope_busqueda(venta, libras, costos, oferta_inicial))
    if not posibles:
        return None
    normal = max(t.comprar_ahora_y_subasta for t in posibles)
    ofertas = max(t.mejor_oferta for t in posibles)
    if tope_manual is not None:
        en_dolares = Decimal(tope_manual.valor) / costos.factor_tarjeta
        manual = CentavosUSD(redondear_peso(en_dolares * _CIEN))
        normal, ofertas = min(normal, manual), min(ofertas, manual)
    if normal.valor <= 0:
        return None
    return TopesBusqueda(normal, ofertas)
