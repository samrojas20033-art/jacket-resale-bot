"""Paso 8 de la Fase 2: puntaje de precio/calidad de 0 a 100 y alertas de autenticidad."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo.configuracion import validar
from nucleo.dinero import ValorInvalidoError
from nucleo.puntaje import ParametrosPuntaje, SenalesAnuncio, calcular_puntaje, pocas_fotos

PARAMETROS = validar({"falsificacion": {"minimo_fotos": 5}}).configuracion.parametros_puntaje()


def _senales(**cambios: object) -> SenalesAnuncio:
    datos: dict[str, object] = {
        "condicion": "nueva_con_etiquetas",
        "fotos": 8,
        "vendedor_positivas": Decimal(100),
        "reputacion_minima": Decimal(99),
        "marca_confirmada": True,
        "tipo_confirmado": True,
    }
    datos.update(cambios)
    return SenalesAnuncio(**datos)  # type: ignore[arg-type]


def _puntos(margen: str = "1.2", *, falsificacion: bool = False, **cambios: object) -> int:
    return calcular_puntaje(Decimal(margen), _senales(**cambios), falsificacion, PARAMETROS).total


def test_el_mejor_anuncio_posible_saca_100() -> None:
    assert _puntos() == 100


def test_margen_vale_en_proporcion_hasta_el_margen_completo() -> None:
    assert _puntos("0.6") == 80  # 20 de 40
    assert _puntos("3") == 100  # no pasa de 40
    assert _puntos("-0.5") == 60  # no resta


@pytest.mark.parametrize(
    ("positivas", "esperado"),
    [("100", 100), ("99.5", 95), ("99", 90), ("98.9", 80), (None, 80)],
)
def test_reputacion_vale_la_mitad_en_el_minimo_y_todo_en_100(
    positivas: str | None, esperado: int
) -> None:
    valor = None if positivas is None else Decimal(positivas)
    assert _puntos(vendedor_positivas=valor) == esperado


def test_minimo_de_reputacion_en_100() -> None:
    assert _puntos(reputacion_minima=Decimal(100)) == 100


def test_condicion() -> None:
    assert _puntos(condicion="nueva_sin_etiquetas") == 98  # 12,75 de 15, mitad hacia arriba
    assert _puntos(condicion="usada") == 96  # 10,5 de 15


def test_fotos_en_proporcion_y_resta_con_menos_de_5() -> None:
    assert _puntos(fotos=5) == 94  # 9,375 de 15
    assert _puntos(fotos=20) == 100
    assert _puntos(fotos=4) == 83  # 7,5 de 15 y resta 10
    assert pocas_fotos(4, PARAMETROS)
    assert not pocas_fotos(5, PARAMETROS)


def test_marca_y_modelo_la_mitad_cada_uno() -> None:
    assert _puntos(marca_confirmada=False) == 95
    assert _puntos(marca_confirmada=False, tipo_confirmado=False) == 90


def test_falsificacion_resta_40() -> None:
    assert _puntos(falsificacion=True) == 60


def test_el_desglose_explica_el_total() -> None:
    puntaje = calcular_puntaje(Decimal("0.6"), _senales(fotos=4), True, PARAMETROS)
    assert dict(puntaje.partes) == {
        "margen": Decimal(20),
        "reputación del vendedor": Decimal(20),
        "condición": Decimal(15),
        "fotos": Decimal("7.5"),
        "marca y modelo": Decimal(10),
        "posible falsificación": Decimal(-40),
        "menos fotos de las debidas": Decimal(-10),
    }
    assert puntaje.total == 23  # 22,5 hacia arriba


def test_los_pesos_se_cambian_en_configuracion() -> None:
    solo_margen = validar(
        {
            "puntaje": {
                "peso_margen": 10,
                "peso_reputacion": 0,
                "peso_condicion": 0,
                "peso_fotos": 0,
                "peso_marca_modelo": 0,
            }
        }
    ).configuracion.parametros_puntaje()
    # Aunque los pesos no sumen 100, el puntaje sigue yendo de 0 a 100.
    assert calcular_puntaje(Decimal("0.6"), _senales(), False, solo_margen).total == 50


def test_todos_los_pesos_en_cero_no_se_aceptan() -> None:
    ceros = dict.fromkeys(
        ("peso_margen", "peso_reputacion", "peso_condicion", "peso_fotos", "peso_marca_modelo"), 0
    )
    resultado = validar({"puntaje": ceros})
    assert not resultado.es_valida
    assert resultado.configuracion.parametros_puntaje().peso_marca_modelo == 10


def test_parametros_invalidos() -> None:
    with pytest.raises(ValorInvalidoError):
        ParametrosPuntaje(margen_completo=Decimal(0))
    with pytest.raises(ValorInvalidoError):
        ParametrosPuntaje(fotos_completas=0)


@given(
    margen=st.decimals(min_value=-2, max_value=20, places=4),
    mas=st.decimals(min_value=0, max_value=5, places=4),
    fotos=st.integers(min_value=0, max_value=50),
    positivas=st.none() | st.decimals(min_value=0, max_value=100, places=1),
    condicion=st.sampled_from(["usada", "nueva_sin_etiquetas", "nueva_con_etiquetas"]),
    falsificacion=st.booleans(),
)
def test_siempre_entre_0_y_100_y_mas_margen_nunca_resta(
    margen: Decimal,
    mas: Decimal,
    fotos: int,
    positivas: Decimal | None,
    condicion: str,
    falsificacion: bool,
) -> None:
    senales = _senales(fotos=fotos, vendedor_positivas=positivas, condicion=condicion)
    menor = calcular_puntaje(margen, senales, falsificacion, PARAMETROS).total
    mayor = calcular_puntaje(margen + mas, senales, falsificacion, PARAMETROS).total
    assert 0 <= menor <= mayor <= 100
