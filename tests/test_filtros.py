"""Paso 7 de la Fase 2: qué anuncios sirven (marca, talla, tipo, palabras y reputación)."""

import time
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo.configuracion import Configuracion
from nucleo.dinero import Pesos
from nucleo.filtros import (
    Anuncio,
    filtrar,
    medida_axila,
    palabra_descartada,
    talla_del_anuncio,
    tipo_de_chaqueta,
)
from nucleo.marcas import Catalogo, Marca

CONFIG = Configuracion()
CATALOGO = CONFIG.catalogo()
PARAMETROS = CONFIG.parametros_filtro()


def _marca(nombre: str):
    marca = CATALOGO.clasificar(nombre).marca
    assert marca is not None
    return marca


def _anuncio(titulo: str = "Barbour Bedale Waxed Jacket M", **cambios: object) -> Anuncio:
    datos: dict[str, object] = {
        "titulo": titulo,
        "condicion": "usada",
        "aspectos": {"Brand": "Barbour", "Size": "M"},
        "vendedor_positivas": Decimal("99.5"),
        "vendedor_calificaciones": 300,
    }
    datos.update(cambios)
    return Anuncio(**datos)  # type: ignore[arg-type]


# --- Palabras que descartan --------------------------------------------------------------


@pytest.mark.parametrize(
    ("titulo", "palabra"),
    [
        ("Barbour Lifestyle Quilted Jacket", None),
        ("Barbour Bedale Style Jacket", "style"),
        ("Barbour Liner Only", "liner only"),
        ("Barbour Gilet", "gilet"),
        ("barbour WAX JACKET (REPLICA)", "replica"),
        ("Moncler réplica 1:1", "replica"),
        ("Moncler jacket 1:1", "1:1"),
        ("Barbour jacket 11:10", None),
        ("Barbour Liner   only M", "liner only"),
        ("Barbour jacket with liner", None),
        ("Filson Investment Piece Typewriter Cloth", None),
    ],
)
def test_palabras_completas(titulo: str, palabra: str | None) -> None:
    assert palabra_descartada(titulo, PARAMETROS.palabras_descartadas) == palabra


@given(
    st.sampled_from(PARAMETROS.palabras_descartadas),
    st.text("bcdfghjklmnpqrsz", min_size=1, max_size=4),
)
def test_una_palabra_pegada_a_otras_letras_no_descarta(palabra: str, pegado: str) -> None:
    assert palabra_descartada(f"Barbour {pegado}{palabra}{pegado}", (palabra,)) is None
    assert palabra_descartada(f"Barbour {palabra.upper()} jacket", (palabra,)) == palabra


# --- Talla -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("marca", "aspecto", "titulo", "estado", "talla"),
    [
        ("Barbour", "M", "Barbour jacket", "sirve", "M"),
        ("Barbour", "Large", "Barbour jacket", "sirve", "L"),
        ("Barbour", "XL", "Barbour jacket", "no_sirve", None),
        ("Barbour", "S", "Barbour jacket", "no_sirve", None),
        ("Barbour", None, "Barbour Men's Waxed Jacket Size L", "sirve", "L"),
        ("Barbour", None, "Barbour Men's Waxed Jacket", "revisar", None),
        ("Barbour", None, "Barbour Ashby C40 wax", "sirve", "M"),
        ("Barbour", None, "Barbour Ashby X-Large", "no_sirve", None),
        ("Barbour", None, "Barbour Ashby Extra Large", "no_sirve", None),
        ("Barbour", "M", "Barbour Ashby XXL", "revisar", None),
        ("Barbour", "48", "Barbour jacket", "revisar", None),
        ("Barbour", None, "Barbour M or L jacket", "sirve", "M"),
        ("Barbour", None, "Barbour S/M jacket", "revisar", None),
        ("Moncler", "2", "Moncler Maya", "sirve", "M"),
        ("Moncler", None, "Moncler Maya size 3", "sirve", "L"),
        ("Moncler", None, "Moncler 3 in 1 jacket", "revisar", None),
        ("Belstaff", None, "Belstaff Trialmaster IT 50", "sirve", "L"),
    ],
)
def test_talla(
    marca: str, aspecto: str | None, titulo: str, estado: str, talla: str | None
) -> None:
    aspectos = {} if aspecto is None else {"Size": aspecto}
    resultado = talla_del_anuncio(_marca(marca), aspectos, titulo, ("M", "L"))
    assert (resultado.estado, resultado.talla) == (estado, talla)


def test_solo_las_tallas_que_acepto() -> None:
    barbour = _marca("Barbour")
    assert talla_del_anuncio(barbour, {"Size": "M"}, "x", ("L",)).estado == "no_sirve"
    assert talla_del_anuncio(barbour, {"Size": "C40"}, "x", ("L",)).talla == "L"


@pytest.mark.parametrize(
    ("texto", "medida"),
    [
        ('Barbour M pit to pit 22.5"', "22.5 in"),
        ("pit-to-pit: 23 inches", "23 in"),
        ("P2P 56cm", "56 cm"),
        ('measures 22" pit to pit', "22 in"),
        ("pit to pit measurement available", None),
        ("Barbour A101 M", None),
    ],
)
def test_medida_de_axila_a_axila(texto: str, medida: str | None) -> None:
    assert medida_axila(texto) == medida


@pytest.mark.parametrize("relleno", [" ", "\n", "\t "])
def test_una_descripcion_llena_de_espacios_no_traba_el_bot(relleno: str) -> None:
    """Hallazgo de la revisión de seguridad: el patrón tardaba con muchos espacios seguidos."""
    inicio = time.perf_counter()
    assert medida_axila("22" + relleno * 100_000 + "x") is None
    assert medida_axila("22 " * 50_000) is None
    assert time.perf_counter() - inicio < 2


@pytest.mark.parametrize("escrita", ["-", "???", "—"])
def test_una_marca_ilegible_no_coincide_con_ninguna(escrita: str) -> None:
    """Hallazgo de la revisión de seguridad: una marca sin nombre de eBay aceptaba «-»."""
    catalogo = Catalogo([Marca("Barbour", Pesos(700_000))])
    anuncio = _anuncio("Chaqueta sin nombre M", aspectos={"Brand": escrita, "Size": "M"})
    assert filtrar(anuncio, catalogo, PARAMETROS).marca is None


# --- Tipo y peso -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("marca", "aspectos", "titulo", "tipo", "revisar"),
    [
        ("Barbour", {}, "Barbour Waxed Jacket", "encerada", False),
        ("Barbour", {}, "Barbour Liddesdale Quilted Jacket", "acolchada", False),
        ("Barbour", {}, "Barbour wax jacket leather collar", "encerada", False),
        ("Barbour", {}, "Barbour Bedale button down", "encerada", True),
        ("Barbour", {"Outer Shell Material": "Waxed Cotton"}, "Barbour Bedale", "encerada", False),
        ("Barbour", {"Lining Material": "Wool"}, "Barbour waxed", "encerada", False),
        ("Barbour", {}, "Barbour wax jacket wool lined", "encerada", True),
        ("Canada Goose", {}, "Canada Goose Down Parka", "parka", False),
        ("Moncler", {}, "Moncler puffer", "plumas", False),
        ("Burberry", {"Style": "Trench Coat"}, "Burberry coat", "gabardina", False),
        ("Schott NYC", {}, "Schott Perfecto", "cuero", True),
    ],
)
def test_tipo(marca: str, aspectos: dict[str, str], titulo: str, tipo: str, revisar: bool) -> None:
    resultado = tipo_de_chaqueta(_marca(marca), aspectos, titulo, PARAMETROS.pesos)
    assert (resultado.tipo, resultado.revisar) == (tipo, revisar)
    assert resultado.libras == PARAMETROS.pesos[tipo]


# --- Todo junto --------------------------------------------------------------------------


def test_un_anuncio_bueno_pasa_sin_avisos() -> None:
    resultado = filtrar(_anuncio(), CATALOGO, PARAMETROS)
    assert resultado.sirve
    assert resultado.revisar == ()
    assert (resultado.marca, resultado.talla, resultado.tipo) == ("Barbour", "M", "encerada")
    assert resultado.libras == Decimal(4)


@pytest.mark.parametrize("escrita", ["Arc’teryx", "ARCTERYX", "Arc'teryx", "Arc teryx"])
def test_la_marca_no_depende_de_apostrofos(escrita: str) -> None:
    anuncio = _anuncio("Arc'teryx shell M", aspectos={"Brand": escrita, "Size": "M"})
    assert filtrar(anuncio, CATALOGO, PARAMETROS).marca == "Arc'teryx"


def test_marca_fuera_de_la_lista_se_descarta() -> None:
    anuncio = _anuncio("Zara waxed jacket M", aspectos={"Brand": "Zara", "Size": "M"})
    resultado = filtrar(anuncio, CATALOGO, PARAMETROS)
    assert not resultado.sirve
    assert "marca" in resultado.descartes[0]


def test_sin_marca_en_los_datos_se_busca_en_el_titulo_y_se_marca() -> None:
    anuncio = _anuncio("Vintage C.P. Company shell jacket M", aspectos={"Size": "M"})
    resultado = filtrar(anuncio, CATALOGO, PARAMETROS)
    assert resultado.marca == "C.P. Company"
    assert any("marca" in aviso for aviso in resultado.revisar)


@pytest.mark.parametrize(
    ("condicion", "positivas", "calificaciones", "sirve"),
    [
        ("usada", "98", 20, True),
        ("usada", "97.9", 500, False),
        ("usada", "100", 19, False),
        ("nueva_sin_etiquetas", "98.9", 500, False),
        ("nueva_con_etiquetas", "99", 50, True),
        ("nueva_con_etiquetas", "99", 49, False),
        ("usada", None, 500, False),
        ("usada", "99", None, False),
    ],
)
def test_reputacion_segun_la_condicion(
    condicion: str, positivas: str | None, calificaciones: int | None, sirve: bool
) -> None:
    anuncio = _anuncio(
        condicion=condicion,
        vendedor_positivas=None if positivas is None else Decimal(positivas),
        vendedor_calificaciones=calificaciones,
    )
    assert filtrar(anuncio, CATALOGO, PARAMETROS).sirve is sirve


def test_nuevas_apagadas() -> None:
    sin_nuevas = Configuracion.model_validate({"compras": {"incluir_nuevas": False}})
    anuncio = _anuncio(condicion="nueva_con_etiquetas")
    assert not filtrar(anuncio, CATALOGO, sin_nuevas.parametros_filtro()).sirve


def test_se_juntan_todos_los_motivos() -> None:
    anuncio = _anuncio(
        "Barbour Bedale Style Jacket XL", aspectos={"Brand": "Barbour", "Size": "XL"}
    )
    assert len(filtrar(anuncio, CATALOGO, PARAMETROS).descartes) == 2
