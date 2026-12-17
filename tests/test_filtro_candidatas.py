"""Paso F5 de la Fase 3: qué candidatas pasan los filtros de la pantalla."""

from decimal import Decimal

import pytest

from nucleo.dinero import CentavosUSD, ValorInvalidoError
from nucleo.filtro_candidatas import (
    FiltroCandidatas,
    Rasgos,
    cumple,
    leer_margen_minimo,
)

CHAQUETA = Rasgos(
    marca="Barbour",
    fuente="eBay",
    tipo_compra="mejor_oferta",
    talla="M",
    tipo_chaqueta="encerada",
    condicion="usada",
    margen=Decimal("0.75"),
    precio=CentavosUSD(4_500),
)
SIN_DATOS = Rasgos(marca=None, fuente="eBay")


def test_sin_filtros_pasan_todas() -> None:
    assert not FiltroCandidatas().activo
    assert cumple(FiltroCandidatas(), CHAQUETA)
    assert cumple(FiltroCandidatas(), SIN_DATOS)


@pytest.mark.parametrize(
    ("filtro", "pasa"),
    [
        (FiltroCandidatas(marcas=frozenset({"barbour"})), True),
        (FiltroCandidatas(marcas=frozenset({"belstaff"})), False),
        (FiltroCandidatas(marcas=frozenset({"belstaff", "barbour"})), True),
        (FiltroCandidatas(fuentes=frozenset({"eBay"})), True),
        (FiltroCandidatas(fuentes=frozenset({"Etsy"})), False),
        (FiltroCandidatas(tipos_compra=frozenset({"mejor_oferta"})), True),
        (FiltroCandidatas(tipos_compra=frozenset({"subasta"})), False),
        (FiltroCandidatas(tallas=frozenset({"m"})), True),
        (FiltroCandidatas(tallas=frozenset({"l"})), False),
        (FiltroCandidatas(tipos_chaqueta=frozenset({"encerada"})), True),
        (FiltroCandidatas(tipos_chaqueta=frozenset({"acolchada"})), False),
        (FiltroCandidatas(condiciones=frozenset({"usada"})), True),
        (FiltroCandidatas(condiciones=frozenset({"nueva_con_etiquetas"})), False),
        (FiltroCandidatas(margen_minimo=Decimal("0.75")), True),
        (FiltroCandidatas(margen_minimo=Decimal("0.7501")), False),
        (FiltroCandidatas(precio_maximo=CentavosUSD(4_500)), True),
        (FiltroCandidatas(precio_maximo=CentavosUSD(4_499)), False),
    ],
)
def test_cada_filtro(filtro: FiltroCandidatas, pasa: bool) -> None:
    assert filtro.activo
    assert cumple(filtro, CHAQUETA) is pasa


def test_deben_cumplirse_todos_a_la_vez() -> None:
    filtro = FiltroCandidatas(marcas=frozenset({"barbour"}), tallas=frozenset({"l"}))
    assert not cumple(filtro, CHAQUETA)


@pytest.mark.parametrize(
    "filtro",
    [
        FiltroCandidatas(marcas=frozenset({"barbour"})),
        FiltroCandidatas(tallas=frozenset({"m"})),
        FiltroCandidatas(margen_minimo=Decimal(0)),
        FiltroCandidatas(precio_maximo=CentavosUSD(100_000)),
    ],
)
def test_lo_que_no_se_sabe_no_cumple(filtro: FiltroCandidatas) -> None:
    assert not cumple(filtro, SIN_DATOS)


def test_la_marca_y_la_talla_se_comparan_sin_mayusculas_ni_signos() -> None:
    rasgos = Rasgos(marca="ARC TERYX", fuente="Manual", talla=" m ")
    filtro = FiltroCandidatas(marcas=frozenset({"arcteryx"}), tallas=frozenset({"m"}))
    assert cumple(filtro, rasgos)


@pytest.mark.parametrize(
    ("texto", "fraccion"),
    [
        ("", None),
        ("  ", None),
        ("60", Decimal("0.6")),
        ("62,5 %", Decimal("0.625")),
        ("62.5", Decimal("0.625")),
        ("0", Decimal(0)),
        ("150", Decimal("1.5")),
    ],
)
def test_leer_el_margen_minimo(texto: str, fraccion: Decimal | None) -> None:
    assert leer_margen_minimo(texto) == fraccion


@pytest.mark.parametrize("texto", ["abc", "-5", "1.200,5", "60%%", "NaN", "1e3"])
def test_un_margen_mal_escrito_se_rechaza(texto: str) -> None:
    with pytest.raises(ValorInvalidoError):
        leer_margen_minimo(texto)
