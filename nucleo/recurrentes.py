"""Gastos que se repiten cada mes (puro): qué meses hay que proponer y en qué fecha."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date

from nucleo.dinero import Pesos, ValorInvalidoError
from nucleo.fechas import Mes


@dataclass(frozen=True, slots=True)
class Recurrente:
    id: str
    categoria: str
    monto: Pesos
    dia: int  # día habitual del mes
    nota: str | None
    desde: Mes  # el primer mes que se propone


@dataclass(frozen=True, slots=True)
class Propuesta:
    recurrente: Recurrente
    mes: Mes
    fecha: date  # el día habitual dentro de ese mes


def validar(monto: Pesos, dia: int) -> None:
    if monto.valor <= 0:
        raise ValorInvalidoError("El gasto debe ser mayor que cero")
    if not 1 <= dia <= 31:
        raise ValorInvalidoError("El día del mes debe estar entre 1 y 31")


def fecha_en(dia: int, mes: Mes) -> date:
    """El día habitual dentro de `mes`; el 31 de un mes corto es su último día."""
    return date(mes.anio, mes.mes, min(dia, mes.ultimo_dia.day))


def exigir_por_confirmar(
    pendientes: Sequence[Propuesta], recurrente_id: str, mes: Mes
) -> Propuesta:
    for p in pendientes:
        if p.recurrente.id == recurrente_id and p.mes == mes:
            return p
    raise ValorInvalidoError("Ese gasto de ese mes ya no está por confirmar: recarga la página")


def propuestas(
    recurrentes: Sequence[Recurrente],
    resueltos: Collection[tuple[str, Mes]],
    *,
    hasta: Mes,
    cerrado_hasta: Mes | None,
) -> list[Propuesta]:
    """Cada mes abierto, desde que empieza cada gasto hasta `hasta`, que no esté confirmado ni
    saltado (`resueltos`: identificador y mes). Del mes más viejo al más nuevo."""
    lista: list[Propuesta] = []
    for r in recurrentes:
        inicio = r.desde if cerrado_hasta is None else max(r.desde, cerrado_hasta.siguiente)
        lista += [
            Propuesta(r, mes, fecha_en(r.dia, mes))
            for mes in Mes.rango(inicio, hasta)
            if (r.id, mes) not in resueltos
        ]
    return sorted(lista, key=lambda p: (p.fecha, p.recurrente.categoria, p.recurrente.id))
