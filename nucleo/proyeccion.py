"""Hacia adelante (puro): caja proyectada, cuánto puedo comprar, punto de equilibrio y crecimiento.

Las fórmulas son las de la sección 5. La proyección de crecimiento no es una promesa: supone que
todo se reinvierte con la misma rentabilidad.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal

from nucleo.dinero import Pesos, ValorInvalidoError, redondear_peso

# Meses cerrados que se promedian; con menos, la proyección es poco confiable.
MESES_DEL_PROMEDIO = 3


@dataclass(frozen=True, slots=True)
class Partida:
    """Algo que se espera que entre (positivo) o salga (negativo) de la caja en una fecha."""

    fecha: date
    monto: Pesos
    concepto: str


@dataclass(frozen=True, slots=True)
class DiaDeCaja:
    fecha: date
    saldo: Pesos  # como queda la caja al terminar ese día


@dataclass(frozen=True, slots=True)
class CajaProyectada:
    dias: tuple[DiaDeCaja, ...]
    caja_minima: Pesos
    # Plata que ya debía haber entrado: no se cuenta hasta que la registres.
    entradas_atrasadas: tuple[Partida, ...]

    @property
    def _peor(self) -> DiaDeCaja:
        return min(self.dias, key=lambda d: (d.saldo, d.fecha))

    @property
    def minima(self) -> Pesos:
        return self._peor.saldo

    @property
    def dia_de_la_minima(self) -> date:
        return self._peor.fecha

    @property
    def dia_bajo_el_minimo(self) -> date | None:
        """El primer día en que la caja quedaría por debajo de la caja mínima."""
        return next((d.fecha for d in self.dias if d.saldo < self.caja_minima), None)

    @property
    def alerta(self) -> bool:
        return self.dia_bajo_el_minimo is not None


def proyectar_caja(
    caja_hoy: Pesos,
    partidas: Sequence[Partida],
    *,
    hoy: date,
    semanas: int,
    caja_minima: Pesos,
) -> CajaProyectada:
    """La caja día por día, de hoy a `semanas` semanas.

    Una salida con fecha pasada se cuenta hoy; una entrada atrasada no se cuenta (para no gastar
    plata que no ha llegado).
    """
    if semanas < 1:
        raise ValorInvalidoError("La proyección necesita al menos una semana")
    fin = hoy + timedelta(weeks=semanas)
    por_dia: dict[date, int] = {}
    atrasadas: list[Partida] = []
    for partida in partidas:
        if partida.fecha < hoy and partida.monto.valor > 0:
            atrasadas.append(partida)
            continue
        dia = max(partida.fecha, hoy)
        if dia <= fin:
            por_dia[dia] = por_dia.get(dia, 0) + partida.monto.valor
    saldo = caja_hoy.valor
    dias: list[DiaDeCaja] = []
    for numero in range((fin - hoy).days + 1):
        dia = hoy + timedelta(days=numero)
        saldo += por_dia.get(dia, 0)
        dias.append(DiaDeCaja(dia, Pesos(saldo)))
    return CajaProyectada(tuple(dias), caja_minima, tuple(atrasadas))


def cuanto_puedo_comprar(caja: CajaProyectada, *, disponible: Pesos) -> Pesos:
    """`el menor entre disponible y (caja proyectada mínima − caja mínima)`; nunca negativo."""
    return max(min(disponible, caja.minima - caja.caja_minima), Pesos(0))


def promedio(montos: Sequence[Pesos]) -> Pesos | None:
    if not montos:
        return None
    return Pesos(redondear_peso(Decimal(sum(m.valor for m in montos)) / len(montos)))


def _hacia_arriba(valor: Decimal) -> int:
    return int(valor.to_integral_value(rounding=ROUND_CEILING))


def punto_de_equilibrio(gastos_fijos: Pesos, ganancia_promedio: Pesos | None) -> int | None:
    """Chaquetas al mes para cubrir los gastos fijos; `None` si no se gana nada por chaqueta."""
    if ganancia_promedio is None or ganancia_promedio.valor <= 0:
        return None
    return _hacia_arriba(Decimal(gastos_fijos.valor) / ganancia_promedio.valor)


def rentabilidad_mensual(utilidad_neta: Pesos, patrimonio_al_inicio: Pesos) -> Decimal | None:
    """Fracción (0,05 es 5 %); `None` si el mes empezó sin patrimonio."""
    if patrimonio_al_inicio.valor <= 0:
        return None
    return Decimal(utilidad_neta.valor) / Decimal(patrimonio_al_inicio.valor)


@dataclass(frozen=True, slots=True)
class RentabilidadPromedio:
    valor: Decimal
    meses: int

    @property
    def confiable(self) -> bool:
        return self.meses >= MESES_DEL_PROMEDIO


def rentabilidad_promedio(cerrados: Sequence[Decimal | None]) -> RentabilidadPromedio | None:
    """La de los últimos 3 meses cerrados (del más viejo al más nuevo)."""
    ultimos = [r for r in cerrados[-MESES_DEL_PROMEDIO:] if r is not None]
    if not ultimos:
        return None
    return RentabilidadPromedio(sum(ultimos, Decimal(0)) / len(ultimos), len(ultimos))


def _factor(rentabilidad: Decimal) -> Decimal:
    return max(1 + rentabilidad, Decimal(0))


def proyeccion_de_capital(patrimonio: Pesos, rentabilidad: Decimal, meses: int) -> Pesos:
    """`patrimonio × (1 + rentabilidad)^meses`."""
    return Pesos(redondear_peso(patrimonio.valor * _factor(rentabilidad) ** meses))


def meses_para_la_meta(patrimonio: Pesos, meta: Pesos, rentabilidad: Decimal) -> int | None:
    """Meses enteros hasta llegar a la meta; `None` si así nunca se llega."""
    if patrimonio >= meta:
        return 0
    if rentabilidad <= 0 or patrimonio.valor <= 0:
        return None
    factor = _factor(rentabilidad)
    meses = _hacia_arriba((Decimal(meta.valor) / patrimonio.valor).ln() / factor.ln())
    # El logaritmo puede quedar un pelo arriba o abajo de un mes exacto: se comprueba.
    while meses > 0 and patrimonio.valor * factor ** (meses - 1) >= meta.valor:
        meses -= 1
    while patrimonio.valor * factor**meses < meta.valor:
        meses += 1
    return meses


def chaquetas_necesarias(
    patrimonio: Pesos, rentabilidad: Decimal, ganancia_promedio: Pesos | None
) -> int | None:
    """Las que hay que vender el próximo mes para sostener ese ritmo."""
    if rentabilidad <= 0 or patrimonio.valor <= 0:
        return None
    if ganancia_promedio is None or ganancia_promedio.valor <= 0:
        return None
    return _hacia_arriba(patrimonio.valor * rentabilidad / ganancia_promedio.valor)
