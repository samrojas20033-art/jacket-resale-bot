"""Precio base, publicación, piso, calendario de rebajas y cobertura (pruebas 14 a 18 y 43)."""

import itertools
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo.dinero import Pesos, ValorInvalidoError
from nucleo.precios import (
    ParametrosRebajas,
    Rebaja,
    calendario,
    cobertura,
    piso_de_negociacion,
    posponer,
    precio_base,
    precio_de_publicacion,
    precio_tras,
)

REGLAS = ParametrosRebajas()  # 10 %, +10 puntos, liquidación 3 veces entre 30 y 60, $10.000
CINCO = Decimal("0.05")


def _calendario(dias: str = "14", publicado: int = 710000, base: int = 310000) -> list[Rebaja]:
    return list(calendario(Pesos(publicado), Pesos(base), Decimal(dias), REGLAS))


def _dias_y_precios(pasos: list[Rebaja]) -> list[tuple[int, int]]:
    return [(p.dia, p.precio.valor) for p in pasos]


def test_15_precio_base_redondeado_hacia_arriba() -> None:
    assert precio_base(Pesos(305570)) == Pesos(310000)
    assert precio_base(Pesos(310000)) == Pesos(310000)
    assert precio_base(Pesos(305570), costos_de_venta=Pesos(15000)) == Pesos(330000)


def test_14_precio_de_publicacion_y_piso() -> None:
    publicado = precio_de_publicacion(Pesos(670000), CINCO, Pesos(310000))
    assert publicado == Pesos(710000)
    assert piso_de_negociacion(publicado, CINCO, Pesos(310000)) == Pesos(680000)


def test_nunca_se_sugiere_por_debajo_del_precio_base() -> None:
    assert precio_de_publicacion(Pesos(200000), CINCO, Pesos(310000)) == Pesos(310000)
    assert piso_de_negociacion(Pesos(310000), CINCO, Pesos(310000)) == Pesos(310000)


def test_16_calendario() -> None:
    pasos = _calendario()
    assert _dias_y_precios(pasos) == [(21, 640000), (28, 570000), (35, 500000), (42, 310000)]
    assert [p.liquidacion for p in pasos] == [False, False, False, True]


def test_16_un_cambio_a_mano_salta_la_rebaja_que_subiria() -> None:
    primera, segunda, *_ = _calendario()
    assert precio_tras(primera, Pesos(600000)) is None
    assert precio_tras(segunda, Pesos(600000)) == Pesos(570000)
    assert precio_tras(segunda, Pesos(570000)) is None


def test_17_calendario_con_pocos_dias_esperados() -> None:
    pasos = _calendario("9.5")
    assert pasos[0].dia == 14
    assert pasos[-1].dia == 30
    assert pasos[-1].liquidacion
    assert [p.dia for p in pasos] == [14, 21, 28, 30]


def test_liquidacion_nunca_despues_del_dia_60() -> None:
    assert _calendario("40")[-1].dia == 60


def test_si_una_rebaja_coincide_con_la_liquidacion_manda_la_liquidacion() -> None:
    dias = [p.dia for p in _calendario("14")]
    assert len(dias) == len(set(dias))


def test_posponer_corre_esa_y_las_siguientes_sin_pasar_del_dia_60() -> None:
    pasos = _calendario()
    corridos = posponer(pasos, 1, 3, REGLAS)
    assert [p.dia for p in corridos] == [21, 31, 38, 45]
    assert [p.precio for p in corridos] == [p.precio for p in pasos]
    al_final = posponer(_calendario("19"), 0, 10, REGLAS)
    assert al_final[-1].dia == 60
    assert al_final[-1].liquidacion
    assert all(p.dia < 60 for p in al_final[:-1])


def test_posponer_una_rebaja_que_no_existe() -> None:
    with pytest.raises(ValorInvalidoError):
        posponer(_calendario(), 9, 3, REGLAS)


@given(
    publicado=st.integers(1, 500).map(lambda n: n * 10000),
    base=st.integers(1, 5_000_000),
    dias=st.decimals(min_value=1, max_value=365, places=1),
    manual=st.integers(1, 6_000_000),
)
def test_43_ninguna_rebaja_baja_del_base_ni_sube_el_precio(
    publicado: int, base: int, dias: Decimal, manual: int
) -> None:
    piso = precio_base(Pesos(base))
    pasos = calendario(Pesos(publicado), piso, dias, REGLAS)
    assert pasos[-1].liquidacion
    assert 30 <= pasos[-1].dia <= 60
    assert all(a.dia < b.dia for a, b in itertools.pairwise(pasos))
    vigente = Pesos(manual)
    for paso in pasos:
        assert paso.precio >= piso
        nuevo = precio_tras(paso, vigente)
        if nuevo is not None:
            assert piso <= nuevo < vigente
            vigente = nuevo


def test_18_siete_chaquetas_a_una_por_semana_es_demasiado() -> None:
    estado = cobertura(7, ventas_ultimas_8_semanas=8, hubo_ventas=True, ritmo_mes=3, limite=6)
    assert estado.semanas == Decimal(7)
    assert estado.alerta


def test_18_tres_chaquetas_con_el_ritmo_inicial() -> None:
    estado = cobertura(3, ventas_ultimas_8_semanas=0, hubo_ventas=False, ritmo_mes=3, limite=6)
    assert estado.semanas is not None
    assert estado.semanas.quantize(Decimal("0.1")) == Decimal("4.3")
    assert not estado.alerta


def test_si_dejaron_de_venderse_la_cobertura_no_tiene_fin() -> None:
    parado = cobertura(2, ventas_ultimas_8_semanas=0, hubo_ventas=True, ritmo_mes=3, limite=6)
    assert parado.semanas is None
    assert parado.alerta
    vacio = cobertura(0, ventas_ultimas_8_semanas=0, hubo_ventas=True, ritmo_mes=3, limite=6)
    assert vacio.semanas == Decimal(0)
    assert not vacio.alerta
