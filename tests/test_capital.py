"""Pruebas 9 y 24 del prompt: capital de trabajo, disponible y alerta de capital insuficiente."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo.capital import ControlCapital, capital_de_trabajo, control_capital, disponible
from nucleo.dinero import Pesos, ValorInvalidoError


def test_24_el_capital_inicial_no_se_cuenta_dos_veces() -> None:
    # Aportes totales $6.000.000 (el capital inicial de $5.000.000 + otro aporte de $1.000.000).
    capital = capital_de_trabajo(
        aportes_totales=Pesos(6000000),
        retiros=Pesos(300000),
        utilidades_anteriores=Pesos(0),
        utilidad_neta_acumulada=Pesos(500000),
    )
    assert capital == Pesos(6200000)


def test_capital_incluye_utilidades_anteriores_y_acepta_perdidas() -> None:
    assert capital_de_trabajo(Pesos(2000000), Pesos(0), Pesos(150000), Pesos(-50000)) == Pesos(
        2100000
    )


def test_disponible_es_capital_menos_invertido_y_comprometido() -> None:
    assert disponible(Pesos(5000000), Pesos(3000000), Pesos(1200000)) == Pesos(800000)


def test_9_capital_insuficiente_al_ofertar() -> None:
    control = control_capital(
        capital=Pesos(5000000),
        invertido=Pesos(4800000),
        comprometido=Pesos(0),
        nueva_compra=Pesos(349213),
    )
    assert control == ControlCapital(
        disponible_actual=Pesos(200000),
        disponible_despues=Pesos(-149213),
        capital_insuficiente=True,
    )


def test_justo_hasta_quedar_en_cero_no_alerta() -> None:
    control = control_capital(Pesos(1000000), Pesos(400000), Pesos(200000), Pesos(400000))
    assert control.disponible_despues == Pesos(0)
    assert not control.capital_insuficiente


def test_comprometido_cuenta_para_la_alerta() -> None:
    sin = control_capital(Pesos(1000000), Pesos(0), Pesos(0), Pesos(900000))
    con = control_capital(Pesos(1000000), Pesos(0), Pesos(200000), Pesos(900000))
    assert not sin.capital_insuficiente
    assert con.capital_insuficiente


def test_montos_invalidos_se_rechazan() -> None:
    with pytest.raises(ValorInvalidoError):
        capital_de_trabajo(Pesos(-1), Pesos(0), Pesos(0), Pesos(0))
    with pytest.raises(ValorInvalidoError):
        capital_de_trabajo(Pesos(1), Pesos(-1), Pesos(0), Pesos(0))
    with pytest.raises(ValorInvalidoError):
        disponible(Pesos(1), Pesos(-1), Pesos(0))
    with pytest.raises(ValorInvalidoError):
        disponible(Pesos(1), Pesos(0), Pesos(-1))
    with pytest.raises(ValorInvalidoError):
        control_capital(Pesos(1), Pesos(0), Pesos(0), Pesos(-1))


@given(
    capital=st.integers(min_value=-(10**9), max_value=10**10),
    invertido=st.integers(min_value=0, max_value=10**10),
    comprometido=st.integers(min_value=0, max_value=10**10),
    compra=st.integers(min_value=0, max_value=10**10),
)
def test_alerta_si_y_solo_si_el_disponible_queda_negativo(
    capital: int, invertido: int, comprometido: int, compra: int
) -> None:
    control = control_capital(Pesos(capital), Pesos(invertido), Pesos(comprometido), Pesos(compra))
    esperado = capital - invertido - comprometido - compra
    assert control.disponible_despues == Pesos(esperado)
    assert control.capital_insuficiente == (esperado < 0)
