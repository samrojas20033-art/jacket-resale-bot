"""Fase 4, paso A2: caja proyectada (prueba 36), punto de equilibrio (34), crecimiento (40)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo import proyeccion as py
from nucleo.dinero import Pesos, ValorInvalidoError

HOY = date(2026, 12, 5)


def p(valor: int) -> Pesos:
    return Pesos(valor)


def sale(monto: int, dias: int = 0, concepto: str = "compra") -> py.Partida:
    return py.Partida(HOY + timedelta(days=dias), p(-monto), concepto)


def entra(monto: int, dias: int = 0, concepto: str = "saldo") -> py.Partida:
    return py.Partida(HOY + timedelta(days=dias), p(monto), concepto)


def proyectar(caja: int, partidas: list[py.Partida], minima: int = 0) -> py.CajaProyectada:
    return py.proyectar_caja(p(caja), partidas, hoy=HOY, semanas=8, caja_minima=p(minima))


# --- Prueba 36: flujo de caja ---------------------------------------------------------------


def test_36_flujo_de_caja() -> None:
    partidas = [sale(349_213), sale(500_000), sale(100_000, 5, "envío")]
    caja = proyectar(1_000_000, partidas)
    assert caja.minima == p(50_787)
    assert not caja.alerta
    assert caja.dia_bajo_el_minimo is None
    assert py.cuanto_puedo_comprar(caja, disponible=p(900_000)) == p(50_787)
    peor = proyectar(1_000_000, [*partidas, sale(100_000)])
    assert peor.minima == p(-49_213)
    assert peor.alerta
    assert peor.dia_bajo_el_minimo == HOY + timedelta(days=5)
    assert py.cuanto_puedo_comprar(peor, disponible=p(900_000)) == p(0)


def test_cuanto_puedo_comprar_no_pasa_del_disponible_ni_baja_de_cero() -> None:
    caja = proyectar(1_000_000, [])
    assert py.cuanto_puedo_comprar(caja, disponible=p(300_000)) == p(300_000)
    assert py.cuanto_puedo_comprar(caja, disponible=p(-10)) == p(0)
    con_minima = proyectar(1_000_000, [], minima=800_000)
    assert py.cuanto_puedo_comprar(con_minima, disponible=p(900_000)) == p(200_000)


def test_la_proyeccion_va_dia_por_dia_durante_las_semanas_pedidas() -> None:
    caja = proyectar(100, [sale(40, 3), entra(500, 10), sale(1_000, 57)])
    assert len(caja.dias) == 57  # hoy y las 8 semanas siguientes
    assert caja.dias[0] == py.DiaDeCaja(HOY, p(100))
    assert caja.dias[3].saldo == p(60)
    assert caja.dias[-1].saldo == p(560)  # lo del día 57 queda fuera
    assert caja.dia_de_la_minima == HOY + timedelta(days=3)


def test_lo_que_se_debia_pagar_antes_se_cuenta_hoy_y_lo_que_no_ha_llegado_no_se_cuenta() -> None:
    caja = proyectar(1_000, [sale(300, -4, "envío"), entra(5_000, -1, "saldo vencido")])
    assert caja.dias[0].saldo == p(700)
    assert caja.dias[-1].saldo == p(700)
    assert [x.concepto for x in caja.entradas_atrasadas] == ["saldo vencido"]


def test_ya_estar_bajo_el_minimo_alerta_desde_hoy() -> None:
    caja = proyectar(-5, [])
    assert caja.alerta
    assert caja.dia_bajo_el_minimo == HOY


def test_la_proyeccion_necesita_al_menos_una_semana() -> None:
    with pytest.raises(ValorInvalidoError):
        py.proyectar_caja(p(0), [], hoy=HOY, semanas=0, caja_minima=p(0))


@given(
    caja=st.integers(-1_000_000, 10_000_000),
    movimientos=st.lists(st.tuples(st.integers(-500_000, 500_000), st.integers(-10, 70))),
    nueva=st.integers(0, 2_000_000),
)
def test_una_compra_mas_nunca_mejora_la_caja(
    caja: int, movimientos: list[tuple[int, int]], nueva: int
) -> None:
    partidas = [py.Partida(HOY + timedelta(days=d), p(m), "x") for m, d in movimientos]
    antes = proyectar(caja, partidas)
    despues = proyectar(caja, [*partidas, sale(nueva)])
    assert despues.minima <= antes.minima
    assert antes.minima.valor <= caja or antes.dias[0].saldo.valor > caja
    libre = py.cuanto_puedo_comprar(antes, disponible=p(10_000_000))
    assert libre.valor >= 0
    # Comprar justo eso no hace saltar la alerta que no estaba.
    if not antes.alerta:
        assert not proyectar(caja, [*partidas, sale(libre.valor)]).alerta


# --- Prueba 34: punto de equilibrio ---------------------------------------------------------


def test_34_punto_de_equilibrio() -> None:
    assert py.punto_de_equilibrio(p(120_000), p(250_000)) == 1


def test_punto_de_equilibrio_en_los_bordes() -> None:
    assert py.punto_de_equilibrio(p(0), p(250_000)) == 0
    assert py.punto_de_equilibrio(p(500_000), p(250_000)) == 2
    assert py.punto_de_equilibrio(p(500_001), p(250_000)) == 3
    assert py.punto_de_equilibrio(p(120_000), None) is None
    assert py.punto_de_equilibrio(p(120_000), p(0)) is None


def test_promedio_de_pesos() -> None:
    assert py.promedio([]) is None
    assert py.promedio([p(1), p(2)]) == p(2)  # la mitad hacia arriba
    assert py.promedio([p(-1), p(-2)]) == p(-2)


# --- Prueba 40: crecimiento -----------------------------------------------------------------

CINCO = Decimal("0.05")


def test_40_crecimiento_con_todo_reinvertido() -> None:
    assert py.proyeccion_de_capital(p(6_000_000), CINCO, 6) == p(8_040_574)
    assert py.proyeccion_de_capital(p(6_000_000), CINCO, 12) == p(10_775_138)
    assert py.meses_para_la_meta(p(6_000_000), p(10_000_000), CINCO) == 11
    assert py.chaquetas_necesarias(p(6_000_000), CINCO, p(250_000)) == 2


def test_meses_para_la_meta_en_los_bordes() -> None:
    assert py.meses_para_la_meta(p(100), p(100), CINCO) == 0
    # Justo en un mes exacto no se pasa al siguiente.
    assert py.meses_para_la_meta(p(1_000_000), p(1_102_500), CINCO) == 2
    assert py.meses_para_la_meta(p(100), p(200), Decimal(0)) is None
    assert py.meses_para_la_meta(p(100), p(200), Decimal("-0.1")) is None
    assert py.meses_para_la_meta(p(0), p(200), CINCO) is None


def test_sin_rentabilidad_positiva_no_hay_chaquetas_necesarias() -> None:
    assert py.chaquetas_necesarias(p(6_000_000), Decimal(0), p(250_000)) is None
    assert py.chaquetas_necesarias(p(6_000_000), CINCO, None) is None
    assert py.chaquetas_necesarias(p(0), CINCO, p(250_000)) is None


def test_una_rentabilidad_negativa_encoge_el_capital_sin_pasar_de_cero() -> None:
    assert py.proyeccion_de_capital(p(1_000), Decimal("-0.5"), 2) == p(250)
    assert py.proyeccion_de_capital(p(1_000), Decimal(-3), 3) == p(0)


def test_rentabilidad_del_mes() -> None:
    assert py.rentabilidad_mensual(p(300_000), p(6_000_000)) == CINCO
    assert py.rentabilidad_mensual(p(300_000), p(0)) is None
    assert py.rentabilidad_mensual(p(300_000), p(-1)) is None


def test_la_rentabilidad_promedio_usa_los_ultimos_tres_meses_cerrados() -> None:
    cerrados = [Decimal("0.50"), Decimal("0.03"), Decimal("0.05"), Decimal("0.07")]
    media = py.rentabilidad_promedio(cerrados)
    assert media is not None
    assert (media.valor, media.meses, media.confiable) == (CINCO, 3, True)
    pocas = py.rentabilidad_promedio([None, Decimal("0.10")])
    assert pocas is not None
    assert (pocas.valor, pocas.meses, pocas.confiable) == (Decimal("0.10"), 1, False)
    assert py.rentabilidad_promedio([]) is None
    assert py.rentabilidad_promedio([None]) is None


@given(
    patrimonio=st.integers(1, 10**9),
    meta=st.integers(1, 10**10),
    por_mil=st.integers(1, 1_000),
)
def test_los_meses_para_la_meta_son_los_minimos(patrimonio: int, meta: int, por_mil: int) -> None:
    rentabilidad = Decimal(por_mil) / 1_000
    meses = py.meses_para_la_meta(p(patrimonio), p(meta), rentabilidad)
    assert meses is not None
    crecido = Decimal(patrimonio) * (1 + rentabilidad) ** meses
    assert crecido >= meta
    if meses:
        assert Decimal(patrimonio) * (1 + rentabilidad) ** (meses - 1) < meta
