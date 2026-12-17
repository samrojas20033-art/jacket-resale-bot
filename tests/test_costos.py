"""Pruebas 1 a 4 del prompt (costos, precio máximo, tope de búsqueda) y las del tope de costo.

Contexto común del prompt: Barbour, sales tax 7%, TRM 3.300, recargo 3%, otros costos $0,
precio de venta $600.000, margen mínimo 60%. Los parámetros se fijan aquí, no vienen de config.yaml.
"""

from decimal import ROUND_HALF_UP, Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo.costos import (
    ParametrosCosto,
    TopesBusqueda,
    calcular_costo,
    casillero_usd,
    costo_maximo_exacto,
    ganancia,
    margen,
    precio_maximo,
    precio_maximo_exacto,
    puja_maxima,
    supera_tope,
    tope_busqueda,
)
from nucleo.dinero import TRM, CentavosUSD, Pesos, ValorInvalidoError

VENTA = Pesos(600000)


def parametros(**cambios: object) -> ParametrosCosto:
    base: dict[str, object] = {
        "trm": TRM(Decimal(3300)),
        "recargo_tarjeta": Decimal("0.03"),
        "sales_tax": Decimal("0.07"),
        "margen_minimo": Decimal("0.60"),
    }
    base.update(cambios)
    return ParametrosCosto(**base)  # type: ignore[arg-type]


def a_milesimas(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


# --- Prueba 1: casillero -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("libras", "usd"),
    [("1", 600), ("1.2", 900), ("4", 1500), ("4.1", 1800), ("0.3", 600), ("0", 600)],
)
def test_1_casillero(libras: str, usd: int) -> None:
    assert casillero_usd(Decimal(libras), parametros()) == CentavosUSD(usd)


def test_casillero_rechaza_peso_negativo() -> None:
    with pytest.raises(ValorInvalidoError):
        casillero_usd(Decimal(-1), parametros())


# --- Prueba 2: costo y margen --------------------------------------------------------------


def test_2_costo_ganancia_y_margen() -> None:
    costo = calcular_costo(CentavosUSD(6000), CentavosUSD(1000), Decimal(4), parametros())
    assert costo.sales_tax == CentavosUSD(490)
    assert costo.casillero == CentavosUSD(1500)
    assert costo.costo_usd == CentavosUSD(8990)
    assert costo.costo_cop == Pesos(305570)
    assert ganancia(VENTA, costo) == Pesos(294430)
    assert a_milesimas(margen(VENTA, costo)) == Decimal("0.964")


def test_otros_costos_se_suman_en_pesos() -> None:
    costo = calcular_costo(
        CentavosUSD(6000), CentavosUSD(1000), Decimal(4), parametros(otros_costos=Pesos(50000))
    )
    assert costo.costo_cop == Pesos(355570)


def test_margen_con_costo_cero_se_rechaza() -> None:
    costo = calcular_costo(CentavosUSD(0), CentavosUSD(0), Decimal(0), parametros())
    assert costo.costo_cop.valor > 0  # el casillero mínimo siempre cuesta
    sin_nada = calcular_costo(
        CentavosUSD(0),
        CentavosUSD(0),
        Decimal(1),
        parametros(
            casillero_primera_libra=CentavosUSD(0), casillero_libra_adicional=CentavosUSD(0)
        ),
    )
    with pytest.raises(ValorInvalidoError):
        margen(VENTA, sin_nada)


# --- Prueba 3: precio máximo ---------------------------------------------------------------


def test_3_precio_maximo_y_puja_maxima() -> None:
    p = parametros()
    exacto = precio_maximo_exacto(VENTA, CentavosUSD(1000), Decimal(4), p)
    assert Decimal("79.0902") < exacto < Decimal("79.0903")
    assert precio_maximo(VENTA, CentavosUSD(1000), Decimal(4), p) == CentavosUSD(7909)
    assert puja_maxima(VENTA, CentavosUSD(1000), Decimal(4), p) == CentavosUSD(7900)


def test_precio_maximo_deja_exactamente_el_margen_minimo() -> None:
    p = parametros()
    exacto = precio_maximo_exacto(VENTA, CentavosUSD(1000), Decimal(4), p)
    # Con el precio exacto, el costo es venta ÷ (1 + margen mínimo) = $375.000.
    sales_tax = (exacto + 10) * p.sales_tax
    costo_cop = (exacto + 10 + sales_tax + 15) * Decimal(3300) * Decimal("1.03")
    assert abs(costo_cop - Decimal(375000)) < Decimal("0.0001")


def test_puja_maxima_nunca_pasa_el_maximo_ni_es_negativa() -> None:
    p = parametros()
    barata = Pesos(100000)  # no alcanza ni para el casillero
    assert precio_maximo(barata, CentavosUSD(1000), Decimal(4), p) == CentavosUSD(0)
    assert puja_maxima(barata, CentavosUSD(1000), Decimal(4), p) == CentavosUSD(0)


@given(
    venta=st.integers(min_value=300_000, max_value=3_000_000),
    envio=st.integers(min_value=0, max_value=5000),
    libras=st.decimals(min_value=Decimal("0.1"), max_value=Decimal(12), places=1),
)
def test_comprar_a_la_puja_maxima_siempre_deja_el_margen_minimo(
    venta: int, envio: int, libras: Decimal
) -> None:
    p = parametros()
    puja = puja_maxima(Pesos(venta), CentavosUSD(envio), libras, p)
    if puja.valor == 0:
        return
    costo = calcular_costo(puja, CentavosUSD(envio), libras, p)
    assert margen(Pesos(venta), costo) >= Decimal("0.60") - Decimal("0.000001")


# --- Prueba 4: tope de búsqueda ------------------------------------------------------------


def test_4_tope_de_busqueda() -> None:
    topes = tope_busqueda(VENTA, Decimal(4), parametros(), Decimal("0.60"))
    assert topes == TopesBusqueda(
        comprar_ahora_y_subasta=CentavosUSD(8909), mejor_oferta=CentavosUSD(14848)
    )


def test_tope_de_busqueda_rechaza_oferta_inicial_invalida() -> None:
    with pytest.raises(ValorInvalidoError):
        tope_busqueda(VENTA, Decimal(4), parametros(), Decimal(0))


# --- Tope de costo máximo ($500.000 puesta en Bogotá) --------------------------------------


def con_tope(**cambios: object) -> ParametrosCosto:
    return parametros(
        costo_maximo=Pesos(500000), margen_para_superar_tope=Decimal("0.80"), **cambios
    )


def test_sin_tope_el_costo_maximo_es_venta_entre_uno_mas_margen() -> None:
    assert costo_maximo_exacto(VENTA, parametros()) == Decimal(375000)


def test_tope_que_no_actua_cuando_el_margen_ya_limita_mas() -> None:
    # Barbour a $700.000: 700.000 ÷ 1,6 = $437.500, por debajo del tope.
    assert costo_maximo_exacto(Pesos(700000), con_tope()) == Decimal(437500)


def test_tope_deja_pasar_hasta_el_costo_del_margen_alto() -> None:
    # Venta $1.000.000: el margen mínimo daría $625.000, el tope $500.000 y el margen
    # alto (80%) permite hasta $555.555,56; lo que pasa de $500.000 se muestra aparte.
    maximo = costo_maximo_exacto(Pesos(1000000), con_tope())
    assert Decimal("555555.55") < maximo < Decimal("555555.56")


def test_tope_limita_precio_maximo_y_tope_de_busqueda() -> None:
    p = con_tope()
    venta = Pesos(1000000)
    exacto = precio_maximo_exacto(venta, CentavosUSD(0), Decimal(4), p)
    assert Decimal("138.73") < exacto < Decimal("138.74")
    assert precio_maximo(venta, CentavosUSD(1000), Decimal(4), p) == CentavosUSD(12874)
    # Sin tope, el margen mínimo solo permitiría un precio mucho mayor.
    sin_tope = precio_maximo(venta, CentavosUSD(1000), Decimal(4), parametros())
    assert sin_tope == CentavosUSD(14783)
    topes = tope_busqueda(venta, Decimal(4), p, Decimal("0.60"))
    assert topes.comprar_ahora_y_subasta == CentavosUSD(13874)


def test_supera_tope_usa_menor_o_igual() -> None:
    p = con_tope()
    assert not supera_tope(Decimal(500000), p)
    assert supera_tope(Decimal("500000.01"), p)
    assert not supera_tope(Decimal(1), parametros())  # sin tope configurado


def test_encargo_con_margen_de_encargos_y_el_mismo_tope() -> None:
    # Prueba 25 (Fase 11): precio acordado $700.000, margen 40% y envío USD 10 → USD 113,46.
    p = con_tope(margen_minimo=Decimal("0.40"))
    assert precio_maximo(Pesos(700000), CentavosUSD(1000), Decimal(4), p) == CentavosUSD(11346)
    assert puja_maxima(Pesos(700000), CentavosUSD(1000), Decimal(4), p) == CentavosUSD(11300)


def test_parametros_invalidos_se_rechazan() -> None:
    with pytest.raises(ValorInvalidoError):
        parametros(margen_para_superar_tope=Decimal("0.30"), costo_maximo=Pesos(500000))
    with pytest.raises(ValorInvalidoError):
        parametros(costo_maximo=Pesos(0))
    with pytest.raises(ValorInvalidoError):
        parametros(sales_tax=Decimal("-0.01"))
    with pytest.raises(ValorInvalidoError):
        parametros(margen_minimo=Decimal("-0.5"))
    with pytest.raises(TypeError):
        parametros(sales_tax=0.07)
    with pytest.raises(TypeError):
        parametros(costo_maximo=500000)


def test_libras_y_oferta_inicial_no_aceptan_float() -> None:
    with pytest.raises(TypeError):
        casillero_usd(4.0, parametros())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        tope_busqueda(VENTA, Decimal(4), parametros(), 0.6)  # type: ignore[arg-type]
