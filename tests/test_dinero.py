"""Pruebas de los tipos de dinero, redondeos y repartos exactos (nucleo/dinero.py)."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo.dinero import (
    TRM,
    CentavosUSD,
    Pesos,
    ValorInvalidoError,
    a_pesos,
    leer_dolares,
    leer_pesos,
    redondear_a_multiplo,
    redondear_peso,
    repartir,
)


def test_redondeo_mitad_hacia_arriba_no_al_par() -> None:
    # round() de Python daría 2 y 4 (al par); aquí siempre sube la mitad.
    assert redondear_peso(Decimal("2.5")) == 3
    assert redondear_peso(Decimal("3.5")) == 4
    assert redondear_peso(Decimal("0.5")) == 1
    assert redondear_peso(Decimal("2.4999")) == 2


def test_dinero_no_acepta_float_ni_mezclas() -> None:
    with pytest.raises(TypeError):
        Pesos(1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CentavosUSD(1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        TRM(3300.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Pesos(True)  # un bool no es dinero
    with pytest.raises(TypeError):
        _ = Pesos(1) + CentavosUSD(1)  # type: ignore[operator]


def test_trm_debe_ser_positiva() -> None:
    with pytest.raises(ValorInvalidoError):
        TRM(Decimal(0))
    assert TRM.desde_texto("3.300,50").valor == Decimal("3300.50")


def test_suma_resta_y_orden() -> None:
    assert Pesos(100) + Pesos(50) == Pesos(150)
    assert Pesos(100) - Pesos(150) == Pesos(-50)
    assert Pesos(1) < Pesos(2)
    assert CentavosUSD(8774) + CentavosUSD(1) == CentavosUSD(8775)
    assert -Pesos(5) == Pesos(-5)


def test_usd_a_pesos_con_trm_y_recargo() -> None:
    # Prueba 32 del prompt: USD 87,74 a TRM 3.300 con recargo 3% ≈ $298.228.
    assert a_pesos(CentavosUSD(8774), TRM(Decimal(3300)), Decimal("0.03")) == Pesos(298228)
    # Sin recargo.
    assert a_pesos(CentavosUSD(10000), TRM(Decimal(3300))) == Pesos(330000)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("$1.200.000", 1200000),
        ("1.200.000", 1200000),
        ("1200000", 1200000),
        (" $ 500.000 ", 500000),
        ("0", 0),
        ("1.500", 1500),  # el punto es de miles, nunca decimal
    ],
)
def test_leer_pesos_formato_colombiano(texto: str, esperado: int) -> None:
    assert leer_pesos(texto) == Pesos(esperado)


@pytest.mark.parametrize("texto", ["", "abc", "1,5", "12.34.5", "1.2", "-", "$", "1e6", "١٢"])
def test_leer_pesos_rechaza_lo_dudoso(texto: str) -> None:
    with pytest.raises(ValorInvalidoError):
        leer_pesos(texto)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("87,74", 8774),
        ("87.74", 8774),
        ("USD 87", 8700),
        ("$1,234.50", 123450),
        ("0,5", 50),
        # Error del paso 19: el formato colombiano se leía como 123 centavos.
        ("1.234,50", 123450),
        ("USD 1.234.567,89", 123456789),
        ("1,234,567.89", 123456789),
    ],
)
def test_leer_dolares_coma_o_punto(texto: str, esperado: int) -> None:
    assert leer_dolares(texto) == CentavosUSD(esperado)


def test_leer_dolares_redondea_mitad_arriba_a_centavos() -> None:
    assert leer_dolares("0.005") == CentavosUSD(1)
    assert leer_dolares("0.004") == CentavosUSD(0)


@pytest.mark.parametrize("texto", ["", "abc", "1.2.3,4", "--1"])
def test_leer_dolares_rechaza_lo_dudoso(texto: str) -> None:
    with pytest.raises(ValorInvalidoError):
        leer_dolares(texto)


def test_redondeo_a_multiplo() -> None:
    # Prueba 15: $305.570 → $310.000 hacia arriba.
    assert redondear_a_multiplo(Pesos(305570), 10000, "arriba") == Pesos(310000)
    assert redondear_a_multiplo(Pesos(310000), 10000, "arriba") == Pesos(310000)
    assert redondear_a_multiplo(Pesos(305000), 10000, "cercano") == Pesos(310000)
    assert redondear_a_multiplo(Pesos(304999), 10000, "cercano") == Pesos(300000)
    assert redondear_a_multiplo(Pesos(309999), 10000, "abajo") == Pesos(300000)
    with pytest.raises(ValorInvalidoError):
        redondear_a_multiplo(Pesos(1), 0, "arriba")


def test_reparto_suma_exacta_ejemplo() -> None:
    # 100 entre 3 partes iguales: 34, 33, 33 (los que sobran, a la mayor fracción).
    partes = repartir(100, [1, 1, 1])
    assert sum(partes) == 100
    assert sorted(partes) == [33, 33, 34]


def test_reparto_proporcional_al_peso() -> None:
    # Envío agrupado: total 15.000 entre 4 lb y 2 lb → 10.000 y 5.000.
    assert repartir(15000, [4, 2]) == [10000, 5000]


def test_reparto_con_pesos_decimales_y_orden_estable() -> None:
    assert repartir(10, [Decimal("1.5"), Decimal("1.5")]) == [5, 5]
    # Empate de fracciones: gana la primera parte, siempre igual.
    assert repartir(1, [1, 1]) == [1, 0]


def test_reparto_rechaza_entradas_invalidas() -> None:
    with pytest.raises(ValorInvalidoError):
        repartir(100, [])
    with pytest.raises(ValorInvalidoError):
        repartir(100, [0, 0])
    with pytest.raises(ValorInvalidoError):
        repartir(100, [1, -1])


@given(
    total=st.integers(min_value=-(10**12), max_value=10**12),
    pesos=st.lists(st.integers(min_value=1, max_value=10**6), min_size=1, max_size=30),
)
def test_reparto_siempre_suma_exactamente_el_total(total: int, pesos: list[int]) -> None:
    partes = repartir(total, pesos)
    assert len(partes) == len(pesos)
    assert sum(partes) == total


@given(
    total=st.integers(min_value=0, max_value=10**12),
    pesos=st.lists(st.integers(min_value=1, max_value=10**6), min_size=1, max_size=30),
)
def test_reparto_cada_parte_se_acerca_a_su_proporcion(total: int, pesos: list[int]) -> None:
    suma = sum(pesos)
    for parte, peso in zip(repartir(total, pesos), pesos, strict=True):
        exacto = Decimal(total) * peso / suma
        assert abs(Decimal(parte) - exacto) < 1


@given(valor=st.decimals(min_value=-(10**9), max_value=10**9, allow_nan=False, places=6))
def test_redondeo_a_peso_nunca_se_aleja_medio_peso(valor: Decimal) -> None:
    assert abs(Decimal(redondear_peso(valor)) - valor) <= Decimal("0.5")


@given(n=st.integers(min_value=0, max_value=10**9))
def test_leer_pesos_ida_y_vuelta(n: int) -> None:
    con_puntos = f"{n:,}".replace(",", ".")
    assert leer_pesos(f"${con_puntos}") == Pesos(n) == leer_pesos(str(n))


def test_resta_y_negativo_de_dolares_y_mezclas_en_resta() -> None:
    assert CentavosUSD(500) - CentavosUSD(200) == CentavosUSD(300)
    assert -CentavosUSD(500) == CentavosUSD(-500)
    with pytest.raises(TypeError):
        _ = Pesos(1) - CentavosUSD(1)  # type: ignore[operator]
    with pytest.raises(TypeError):
        _ = CentavosUSD(1) - Pesos(1)  # type: ignore[operator]
    with pytest.raises(TypeError):
        _ = CentavosUSD(1) + Pesos(1)  # type: ignore[operator]


def test_recargo_y_pesos_de_reparto_no_aceptan_float() -> None:
    with pytest.raises(TypeError):
        a_pesos(CentavosUSD(100), TRM(Decimal(3300)), 0.03)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        repartir(100, [1.5, 2.5])  # type: ignore[list-item]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [("3.300", "3300"), ("3300", "3300"), ("3.300,5", "3300.5"), ("3300.5", "3300.5")],
)
def test_trm_desde_texto_variantes(texto: str, esperado: str) -> None:
    assert TRM.desde_texto(texto).valor == Decimal(esperado)


def test_trm_desde_texto_rechaza_basura() -> None:
    with pytest.raises(ValorInvalidoError):
        TRM.desde_texto("abc")
