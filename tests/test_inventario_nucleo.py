"""Fase 3, paso E1: cómo va el precio de una publicación y cómo se reparte una venta."""

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo.dinero import Pesos, ValorInvalidoError
from nucleo.precios import (
    Cambio,
    ParametrosRebajas,
    Seguimiento,
    TipoCambio,
    dias_a_posponer,
    se_puede_posponer,
    seguir,
)
from nucleo.ventas import MedioPago, fecha_de_cobro, repartir_venta

REGLAS = ParametrosRebajas()


def _seguir(*cambios: Cambio, base: int = 310000, dias: str = "14") -> Seguimiento:
    return seguir(Pesos(710000), Pesos(base), Decimal(dias), REGLAS, cambios)


def _pendientes(s: Seguimiento) -> list[tuple[int, int]]:
    return [(p.dia, p.precio.valor) for p in s.pendientes]


def _manual(precio: int) -> Cambio:
    return Cambio(TipoCambio.MANUAL, Pesos(precio))


def _rebaja(dia: int, precio: int) -> Cambio:
    return Cambio(TipoCambio.REBAJA, Pesos(precio), dia=dia)


def test_recien_publicada_no_toca_nada_hasta_el_dia_21() -> None:
    s = _seguir()
    assert s.vigente == Pesos(710000)
    assert s.toca(20) is None
    assert s.proxima(20) == s.pendientes[0]
    assert s.toca(21) == s.pendientes[0]


def test_16_el_cambio_a_mano_salta_la_rebaja_del_dia_21() -> None:
    s = _seguir(_manual(600000))
    assert _pendientes(s) == [(28, 570000), (35, 500000), (42, 310000)]


def test_si_hay_varias_vencidas_toca_la_ultima_y_cubre_las_anteriores() -> None:
    s = _seguir()
    toca = s.toca(30)
    assert toca is not None
    assert (toca.dia, toca.precio.valor) == (28, 570000)
    despues = _seguir(_rebaja(28, 570000))
    assert _pendientes(despues) == [(35, 500000), (42, 310000)]


def test_posponer_corre_las_siguientes_y_la_liquidacion() -> None:
    cambio = dias_a_posponer(_seguir(), 21)
    assert _pendientes(_seguir(cambio)) == [
        (24, 640000),
        (31, 570000),
        (38, 500000),
        (45, 310000),
    ]


def test_posponer_una_atrasada_la_deja_tres_dias_despues_de_hoy() -> None:
    cambio = dias_a_posponer(_seguir(), 30)
    s = _seguir(cambio)
    assert s.pendientes[0].dia == 33
    assert s.toca(30) is None


def test_posponer_no_pasa_del_dia_60() -> None:
    lejos = _seguir(dias_a_posponer(_seguir(), 58))
    assert max(p.dia for p in lejos.pasos) == 60
    assert not se_puede_posponer(_seguir(dias_a_posponer(_seguir(), 90)), REGLAS)


def test_sin_rebajas_pendientes_no_hay_que_posponer() -> None:
    with pytest.raises(ValorInvalidoError):
        dias_a_posponer(_seguir(_manual(310000)), 10)


def test_si_sube_el_costo_las_rebajas_no_bajan_del_precio_base() -> None:
    s = _seguir(base=600000)
    assert _pendientes(s) == [(21, 640000), (28, 600000), (35, 600000), (42, 600000)]
    assert _seguir(_rebaja(28, 600000), base=600000).pendientes == ()


@given(
    publicado=st.integers(10_000, 5_000_000),
    base=st.integers(0, 5_000_000),
    dia=st.integers(0, 90),
    manuales=st.lists(st.integers(1, 5_000_000), max_size=3),
)
def test_43_ninguna_pendiente_baja_de_la_base_ni_sube_el_precio(
    publicado: int, base: int, dia: int, manuales: list[int]
) -> None:
    cambios = [_manual(x) for x in manuales]
    s = seguir(Pesos(publicado), Pesos(base), Decimal(14), REGLAS, cambios)
    assert all(Pesos(base) <= p.precio < s.vigente for p in s.pendientes)
    if s.pendientes:
        pospuesto = seguir(
            Pesos(publicado),
            Pesos(base),
            Decimal(14),
            REGLAS,
            [*cambios, dias_a_posponer(s, dia)],
        )
        assert all(Pesos(base) <= p.precio < pospuesto.vigente for p in pospuesto.pendientes)


def test_la_contraentrega_se_espera_unos_dias_despues() -> None:
    venta = date(2026, 12, 4)
    assert fecha_de_cobro(MedioPago.CONTRAENTREGA, venta, 8) == date(2026, 12, 12)
    assert fecha_de_cobro(MedioPago.NEQUI, venta, 8) == venta


@given(
    precio=st.integers(10, 10_000_000),
    vigentes=st.lists(st.integers(10_000, 2_000_000), min_size=1, max_size=5),
    domicilio=st.integers(0, 100_000),
    fraccion=st.integers(0, 100),
)
def test_43_el_reparto_de_una_venta_suma_exacto(
    precio: int, vigentes: list[int], domicilio: int, fraccion: int
) -> None:
    precio += 5_000_000  # que a cada chaqueta le toque algo
    cobrado = (precio + domicilio) * fraccion // 100
    partes = repartir_venta(
        Pesos(precio),
        [Pesos(v) for v in vigentes],
        cobrado=Pesos(cobrado),
        domicilio_cobrado=Pesos(domicilio),
    )
    assert sum(p.precio.valor for p in partes) == precio
    assert sum(p.domicilio_cobrado.valor for p in partes) == domicilio
    assert sum(p.cobrado.valor for p in partes) == cobrado
    for p in partes:
        assert 0 <= p.quedo_debiendo.valor <= p.precio.valor + p.domicilio_cobrado.valor
