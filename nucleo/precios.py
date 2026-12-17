"""Precio base, publicación, piso de negociación, calendario de rebajas y cobertura de inventario.

Son las fórmulas de la Fase 9 que ya se usan en la Fase 3, con los valores iniciales; la Fase 9
solo les suma lo aprendido. Nada de lo que se sugiere baja del precio base (punto de
equilibrio), y ni una rebaja ni la liquidación suben el precio.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from nucleo.dinero import Pesos, ValorInvalidoError, redondear_a_multiplo, redondear_peso

_UNO = Decimal(1)
_CIEN = Decimal(100)
_VECES_PRIMERA = Decimal("1.5")
_VECES_SIGUIENTES = Decimal("0.5")
_MINIMO_DIAS = Decimal(7)
SEMANAS_DE_VENTAS = 8
DIAS_AL_POSPONER = 3


@dataclass(frozen=True, slots=True)
class ParametrosRebajas:
    """Valores iniciales de la sección 5. Las rebajas son fracciones (0,10 = 10 %)."""

    primera: Decimal = Decimal("0.10")
    siguientes: Decimal = Decimal("0.10")  # puntos que suma cada rebaja
    liquidacion_multiplo: int = 3
    liquidacion_minimo: int = 30
    liquidacion_maximo: int = 60
    redondeo: int = 10_000

    def __post_init__(self) -> None:
        if self.primera < 0 or self.siguientes < 0:
            raise ValorInvalidoError("Las rebajas no pueden ser negativas")
        if not 0 < self.liquidacion_minimo <= self.liquidacion_maximo:
            raise ValorInvalidoError("Los días de liquidación no tienen sentido")


@dataclass(frozen=True, slots=True)
class Rebaja:
    """Un paso del calendario: días desde la publicación y precio al que se baja."""

    dia: int
    precio: Pesos
    liquidacion: bool = False


@dataclass(frozen=True, slots=True)
class Cobertura:
    """`semanas` es `None` cuando hay chaquetas sin vender y no se ha vendido nada hace rato."""

    semanas: Decimal | None
    alerta: bool


def _fraccion(valor: Decimal, nombre: str) -> Decimal:
    if not isinstance(valor, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError(f"{nombre} debe ser Decimal")
    if not 0 <= valor < _UNO:
        raise ValorInvalidoError(f"{nombre} debe estar entre 0 % y menos de 100 %")
    return valor


def precio_base(
    costo_total: Pesos,
    costos_de_venta: Pesos = Pesos(0),  # noqa: B008 - Pesos es inmutable
    multiplo: int = 10_000,
) -> Pesos:
    """Costo total más costos de venta, redondeado hacia arriba."""
    if costo_total.valor < 0 or costos_de_venta.valor < 0:
        raise ValorInvalidoError("Los costos no pueden ser negativos")
    return redondear_a_multiplo(costo_total + costos_de_venta, multiplo, "arriba")


def precio_de_publicacion(
    objetivo: Pesos, descuento: Decimal, base: Pesos, multiplo: int = 10_000
) -> Pesos:
    """`objetivo ÷ (1 − descuento de negociación)`, para dejar espacio para negociar."""
    sin_descuento = _UNO - _fraccion(descuento, "El descuento de negociación")
    exacto = Pesos(redondear_peso(Decimal(objetivo.valor) / sin_descuento))
    return max(redondear_a_multiplo(exacto, multiplo, "cercano"), base)


def piso_de_negociacion(
    vigente: Pesos, descuento: Decimal, base: Pesos, multiplo: int = 10_000
) -> Pesos:
    """Lo mínimo que se acepta hoy."""
    con_descuento = Decimal(vigente.valor) * (_UNO - _fraccion(descuento, "El descuento"))
    redondeado = redondear_a_multiplo(Pesos(redondear_peso(con_descuento)), multiplo, "arriba")
    return max(redondeado, base)


def _al_dia(dias: Decimal) -> int:
    return int(dias.quantize(_UNO, rounding=ROUND_HALF_UP))


def _precio_rebajado(publicado: Pesos, rebaja: Decimal, base: Pesos, multiplo: int) -> Pesos:
    exacto = Decimal(publicado.valor) * max(Decimal(0), _UNO - rebaja)
    redondeado = redondear_a_multiplo(Pesos(redondear_peso(exacto)), multiplo, "cercano")
    return max(redondeado, base)


def calendario(
    publicado: Pesos, base: Pesos, dias_esperados: Decimal, reglas: ParametrosRebajas
) -> tuple[Rebaja, ...]:
    """Rebajas desde el día `1,5 × esperados`, cada `0,5 × esperados`, y al final la liquidación
    al precio base. Se calcula una vez, al publicar."""
    if not isinstance(dias_esperados, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError("Los días esperados deben ser Decimal")
    if publicado.valor <= 0 or dias_esperados <= 0:
        raise ValorInvalidoError("El precio publicado y los días esperados deben ser positivos")
    liquidacion = min(
        max(_al_dia(dias_esperados * reglas.liquidacion_multiplo), reglas.liquidacion_minimo),
        reglas.liquidacion_maximo,
    )
    primera = max(_MINIMO_DIAS, dias_esperados * _VECES_PRIMERA)
    intervalo = max(_MINIMO_DIAS, dias_esperados * _VECES_SIGUIENTES)
    pasos: list[Rebaja] = []
    momento = primera
    rebaja = reglas.primera
    while (dia := _al_dia(momento)) < liquidacion:
        pasos.append(Rebaja(dia, _precio_rebajado(publicado, rebaja, base, reglas.redondeo)))
        momento += intervalo
        rebaja += reglas.siguientes
    pasos.append(Rebaja(liquidacion, base, liquidacion=True))
    return tuple(pasos)


def precio_tras(rebaja: Rebaja, vigente: Pesos) -> Pesos | None:
    """El precio nuevo, o `None` si la rebaja se salta porque no baja el precio."""
    return rebaja.precio if rebaja.precio < vigente else None


def posponer(
    pasos: Sequence[Rebaja], desde: int, dias: int, reglas: ParametrosRebajas
) -> tuple[Rebaja, ...]:
    """Corre la rebaja `desde` y las siguientes (también la liquidación), sin pasar del último día.
    Una rebaja que quede el mismo día de la liquidación desaparece: manda la liquidación."""
    if not 0 <= desde < len(pasos) or dias <= 0:
        raise ValorInvalidoError("No hay esa rebaja para posponer")
    corridos = [
        replace(p, dia=min(p.dia + dias, max(p.dia, reglas.liquidacion_maximo)))
        if i >= desde
        else p
        for i, p in enumerate(pasos)
    ]
    fin = corridos[-1].dia
    return tuple(p for p in corridos if p.liquidacion or p.dia < fin)


class TipoCambio(StrEnum):
    """Lo que le pasa al precio de una publicación."""

    REBAJA = "rebaja"  # «Apliqué la rebaja»
    MANUAL = "manual"  # «Cambié el precio»
    POSPUESTA = "pospuesta"  # «Posponer rebaja»


@dataclass(frozen=True, slots=True)
class Cambio:
    """`dia` es el día programado de la rebaja que se aplicó o se pospuso."""

    tipo: TipoCambio
    precio: Pesos | None = None
    dia: int | None = None
    dias: int | None = None  # cuánto se corrió


@dataclass(frozen=True, slots=True)
class Seguimiento:
    """Cómo va el precio de una publicación. `pendientes` son las rebajas que todavía bajan el
    precio vigente, en orden de día."""

    pasos: tuple[Rebaja, ...]
    vigente: Pesos
    pendientes: tuple[Rebaja, ...]

    def toca(self, dia: int) -> Rebaja | None:
        """La rebaja que corresponde hoy (la última de las vencidas), si hay alguna."""
        vencidas = [p for p in self.pendientes if p.dia <= dia]
        return vencidas[-1] if vencidas else None

    def proxima(self, dia: int) -> Rebaja | None:
        """La que toca hoy o, si ninguna ha vencido, la siguiente."""
        return self.toca(dia) or (self.pendientes[0] if self.pendientes else None)


def _indice(pasos: Sequence[Rebaja], dia: int | None) -> int:
    for i, paso in enumerate(pasos):
        if paso.dia == dia:
            return i
    raise ValorInvalidoError("Esa rebaja no está en el calendario")


def seguir(
    publicado: Pesos,
    base: Pesos,
    dias_esperados: Decimal,
    reglas: ParametrosRebajas,
    cambios: Sequence[Cambio] = (),
) -> Seguimiento:
    """Rehace el calendario fijado al publicar y le aplica, en orden, lo que pasó después. Los
    días no dependen del precio base: si el costo cambia, solo cambian los precios."""
    pasos = calendario(publicado, base, dias_esperados, reglas)
    vigente = publicado
    aplicada_hasta = 0
    for cambio in cambios:
        if cambio.tipo is TipoCambio.POSPUESTA:
            if cambio.dias is None:
                raise ValorInvalidoError("Falta cuántos días se pospuso")
            pasos = posponer(pasos, _indice(pasos, cambio.dia), cambio.dias, reglas)
            continue
        if cambio.precio is None or cambio.precio.valor <= 0:
            raise ValorInvalidoError("El precio nuevo debe ser mayor que cero")
        vigente = cambio.precio
        if cambio.tipo is TipoCambio.REBAJA:
            if cambio.dia is None:
                raise ValorInvalidoError("Falta de qué día es la rebaja")
            aplicada_hasta = max(aplicada_hasta, cambio.dia)
    pendientes = tuple(p for p in pasos if p.dia > aplicada_hasta and p.precio < vigente)
    return Seguimiento(pasos, vigente, pendientes)


def dias_a_posponer(seguimiento: Seguimiento, dia: int, dias: int = DIAS_AL_POSPONER) -> Cambio:
    """«Posponer rebaja»: la primera pendiente queda `dias` después de su fecha o, si ya venció,
    de hoy; las siguientes y la liquidación se corren lo mismo, sin pasar del último día."""
    if not seguimiento.pendientes:
        raise ValorInvalidoError("No queda ninguna rebaja por posponer")
    primera = seguimiento.pendientes[0]
    corrimiento = max(0, dia - primera.dia) + dias
    return Cambio(TipoCambio.POSPUESTA, dia=primera.dia, dias=corrimiento)


def se_puede_posponer(seguimiento: Seguimiento, reglas: ParametrosRebajas) -> bool:
    return (
        bool(seguimiento.pendientes) and seguimiento.pendientes[0].dia < reglas.liquidacion_maximo
    )


def fecha_de_rebaja(publicada: date, rebaja: Rebaja) -> date:
    return publicada + timedelta(days=rebaja.dia)


def cobertura(
    sin_vender: int,
    *,
    ventas_ultimas_8_semanas: int,
    hubo_ventas: bool,
    ritmo_mes: int,
    limite: int,
) -> Cobertura:
    """Semanas que dura el inventario al ritmo de ventas. Sin ventas todavía, el ritmo inicial.

    `sin_vender` no cuenta las chaquetas de encargos.
    """
    if sin_vender < 0 or ventas_ultimas_8_semanas < 0 or ritmo_mes <= 0:
        raise ValorInvalidoError("Las cantidades de la cobertura no tienen sentido")
    if sin_vender == 0:
        return Cobertura(Decimal(0), alerta=False)
    if hubo_ventas:
        if ventas_ultimas_8_semanas == 0:
            return Cobertura(None, alerta=True)
        semanas = Decimal(sin_vender * SEMANAS_DE_VENTAS) / ventas_ultimas_8_semanas
    else:
        semanas = Decimal(sin_vender * 52) / (ritmo_mes * 12)
    return Cobertura(semanas, alerta=semanas > limite)
