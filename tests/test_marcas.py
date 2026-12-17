"""Pruebas 10, 19 y 20 del prompt: marcas, tallas y alertas de falsificación."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo.dinero import CentavosUSD, Pesos, ValorInvalidoError
from nucleo.marcas import (
    ALERTA_FALSIFICACION,
    Catalogo,
    Marca,
    ParametrosFalsificacion,
    Referencia,
    alerta_falsificacion,
    excluida_por_precio_bajo,
    mediana,
    normalizar_nombre,
)


def usd(dolares: int) -> CentavosUSD:
    return CentavosUSD(dolares * 100)


BARBOUR = Marca(
    nombre="Barbour",
    precio_inicial=Pesos(700000),
    tipos=("encerada", "acolchada"),
    nombre_ebay="Barbour",
    tallas_m=("M", "Medium", "C38", "C40"),
    tallas_l=("L", "Large", "C40", "C42"),
    precio_minimo_creible=usd(100),
)
BELSTAFF = Marca(nombre="Belstaff", precio_inicial=None, tipos=("encerada", "cuero"))
ARCTERYX = Marca(nombre="Arc'teryx", precio_inicial=None, tipos=("técnica", "plumas"))
CP = Marca(nombre="C.P. Company", precio_inicial=None, tipos=("técnica",))
CATALOGO = Catalogo([BARBOUR, BELSTAFF, ARCTERYX, CP])
PARAMETROS = ParametrosFalsificacion()


# --- Prueba 19: marcas ---------------------------------------------------------------------


def test_19_marca_fuera_de_la_lista_queda_excluida() -> None:
    clasificacion = CATALOGO.clasificar("Zara")
    assert clasificacion.estado == "excluida"
    assert clasificacion.marca is None


def test_19_marca_sin_precio_queda_sin_precio_de_referencia() -> None:
    clasificacion = CATALOGO.clasificar("Belstaff")
    assert clasificacion.estado == "sin_precio_referencia"
    assert clasificacion.marca == BELSTAFF
    assert clasificacion.etiqueta == "sin precio de referencia"
    assert not clasificacion.con_puntaje


def test_marca_con_precio_tiene_puntaje() -> None:
    clasificacion = CATALOGO.clasificar("Barbour")
    assert clasificacion.estado == "con_precio"
    assert clasificacion.con_puntaje
    assert clasificacion.marca == BARBOUR


def test_19_precio_esperado_bajo_el_minimo_queda_excluido() -> None:
    minimo = Pesos(500000)
    assert excluida_por_precio_bajo(Pesos(450000), minimo)
    assert not excluida_por_precio_bajo(Pesos(500000), minimo)
    assert not excluida_por_precio_bajo(Pesos(700000), minimo)


@pytest.mark.parametrize(
    "escrito", ["barbour", "BARBOUR", " Barbour ", "Bàrbour", "Barbour®".replace("®", "")]
)
def test_nombre_de_marca_ignora_mayusculas_acentos_y_espacios(escrito: str) -> None:
    assert CATALOGO.clasificar(escrito).marca == BARBOUR


@pytest.mark.parametrize("escrito", ["Arc'teryx", "ARCTERYX", "Arc’teryx", "arc teryx"])
def test_marcas_con_apostrofe_o_espacio(escrito: str) -> None:
    assert CATALOGO.clasificar(escrito).marca == ARCTERYX


@pytest.mark.parametrize("escrito", ["C.P. Company", "CP Company", "c p company", "cpcompany"])
def test_marcas_con_puntos(escrito: str) -> None:
    assert CATALOGO.clasificar(escrito).marca == CP


def test_nombre_vacio_o_sin_letras_queda_excluido() -> None:
    assert CATALOGO.clasificar("").estado == "excluida"
    assert CATALOGO.clasificar(" ... ").estado == "excluida"


def test_catalogo_rechaza_marcas_repetidas_y_nombres_vacios() -> None:
    with pytest.raises(ValorInvalidoError):
        Catalogo([BARBOUR, Marca(nombre="BARBOUR", precio_inicial=None)])
    with pytest.raises(ValorInvalidoError):
        Marca(nombre="  ", precio_inicial=None)
    with pytest.raises(ValorInvalidoError):
        Marca(nombre="X", precio_inicial=Pesos(0))
    with pytest.raises(ValorInvalidoError):
        Marca(nombre="X", precio_inicial=None, precio_minimo_creible=usd(0))
    assert normalizar_nombre("C.P. Company") == "cpcompany"


def test_catalogo_conserva_el_orden_y_lista_las_marcas_con_precio() -> None:
    assert [m.nombre for m in CATALOGO.marcas] == [
        "Barbour",
        "Belstaff",
        "Arc'teryx",
        "C.P. Company",
    ]
    assert [m.nombre for m in CATALOGO.con_precio()] == ["Barbour"]


# --- Tallas --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "talla", ["M", "m", "Medium", "L", "Large", "C38", "c40", "C 42", "Size M", "Talla L", "c-38"]
)
def test_barbour_acepta_las_tallas_equivalentes_a_m_y_l(talla: str) -> None:
    assert BARBOUR.talla_aceptada(talla)


@pytest.mark.parametrize("talla", ["S", "XL", "XXL", "C36", "C44", "42", "", "Small"])
def test_barbour_rechaza_las_demas_tallas(talla: str) -> None:
    assert not BARBOUR.talla_aceptada(talla)


def test_talla_equivalente_dice_si_es_m_o_l() -> None:
    assert BARBOUR.equivalencia("Medium") == "M"
    assert BARBOUR.equivalencia("C42") == "L"
    assert BARBOUR.equivalencia("C40") == "M"  # empate: gana M (tallas_m se revisa primero)
    assert BARBOUR.equivalencia("XL") is None


def test_marca_sin_tallas_confirmadas_no_acepta_ninguna() -> None:
    assert not BELSTAFF.talla_aceptada("M")


# --- Prueba 10 y 20: falsificación ---------------------------------------------------------


def test_10_barbour_nueva_a_usd_60_es_posible_falsificacion() -> None:
    alerta = alerta_falsificacion(usd(60), "nueva", BARBOUR, None, PARAMETROS)
    assert alerta is not None
    assert alerta.mensaje == ALERTA_FALSIFICACION == "posible falsificación — revisar"
    assert alerta.motivos == ("bajo_minimo_creible",)


def test_barbour_nueva_a_usd_100_o_mas_no_alerta() -> None:
    assert alerta_falsificacion(usd(100), "nueva", BARBOUR, None, PARAMETROS) is None
    assert alerta_falsificacion(usd(180), "nueva", BARBOUR, None, PARAMETROS) is None
    assert alerta_falsificacion(CentavosUSD(9999), "nueva", BARBOUR, None, PARAMETROS) is not None


def test_el_minimo_creible_solo_aplica_a_las_nuevas() -> None:
    assert alerta_falsificacion(usd(60), "usada", BARBOUR, None, PARAMETROS) is None


def test_20_con_mediana_300_un_anuncio_de_100_alerta_y_uno_de_130_no() -> None:
    similares = [usd(v) for v in (280, 290, 300, 310, 320)]
    assert mediana(similares) == Decimal(30000)
    alerta = alerta_falsificacion(usd(100), "usada", BELSTAFF, Referencia.de(similares), PARAMETROS)
    assert alerta is not None
    assert alerta.motivos == ("bajo_mediana",)
    assert (
        alerta_falsificacion(usd(130), "usada", BELSTAFF, Referencia.de(similares), PARAMETROS)
        is None
    )


def test_exactamente_el_40_por_ciento_de_la_mediana_no_alerta() -> None:
    similares = [usd(300)] * 5
    assert (
        alerta_falsificacion(usd(120), "usada", BELSTAFF, Referencia.de(similares), PARAMETROS)
        is None
    )
    assert alerta_falsificacion(
        CentavosUSD(11999), "usada", BELSTAFF, Referencia.de(similares), PARAMETROS
    )


def test_con_menos_de_5_anuncios_parecidos_no_se_usa_la_mediana() -> None:
    similares = [usd(300)] * 4
    assert (
        alerta_falsificacion(usd(10), "usada", BELSTAFF, Referencia.de(similares), PARAMETROS)
        is None
    )


def test_la_mediana_aplica_tambien_a_marcas_sin_precio_minimo_y_a_nuevas() -> None:
    similares = [usd(300)] * 5
    assert (
        alerta_falsificacion(usd(100), "nueva", BELSTAFF, Referencia.de(similares), PARAMETROS)
        is not None
    )


def test_dos_motivos_a_la_vez() -> None:
    similares = [usd(400)] * 5
    alerta = alerta_falsificacion(usd(60), "nueva", BARBOUR, Referencia.de(similares), PARAMETROS)
    assert alerta is not None
    assert alerta.motivos == ("bajo_minimo_creible", "bajo_mediana")


def test_marca_sin_minimo_creible_no_alerta_por_ese_motivo() -> None:
    assert alerta_falsificacion(usd(1), "nueva", BELSTAFF, None, PARAMETROS) is None


def test_mediana_de_cantidad_par_y_vacia() -> None:
    assert mediana([usd(1), usd(2)]) == Decimal(150)
    assert mediana([usd(5)]) == Decimal(500)
    with pytest.raises(ValorInvalidoError):
        mediana([])


def test_parametros_de_falsificacion_invalidos() -> None:
    with pytest.raises(ValorInvalidoError):
        ParametrosFalsificacion(fraccion_mediana=Decimal(0))
    with pytest.raises(ValorInvalidoError):
        ParametrosFalsificacion(fraccion_mediana=Decimal("1.5"))
    with pytest.raises(ValorInvalidoError):
        ParametrosFalsificacion(minimo_anuncios=0)
    with pytest.raises(TypeError):
        ParametrosFalsificacion(fraccion_mediana=0.4)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        ParametrosFalsificacion(minimo_anuncios=5.0)  # type: ignore[arg-type]


@given(
    precios=st.lists(st.integers(min_value=1, max_value=10**7), min_size=1, max_size=40),
)
def test_mediana_esta_entre_el_minimo_y_el_maximo(precios: list[int]) -> None:
    valor = mediana([CentavosUSD(p) for p in precios])
    assert min(precios) <= valor <= max(precios)


@given(
    mediana_usd=st.integers(min_value=50, max_value=5000),
    precio=st.integers(min_value=1, max_value=10**6),
)
def test_alerta_por_mediana_si_y_solo_si_el_precio_es_menor_al_40_por_ciento(
    mediana_usd: int, precio: int
) -> None:
    similares = [usd(mediana_usd)] * 5
    alerta = alerta_falsificacion(
        CentavosUSD(precio), "usada", BELSTAFF, Referencia.de(similares), PARAMETROS
    )
    assert (alerta is not None) == (precio * 10 < mediana_usd * 100 * 4)


def test_etiquetas_de_excluida_y_con_precio() -> None:
    assert CATALOGO.clasificar("Zara").etiqueta == "marca fuera de la lista"
    assert CATALOGO.clasificar("Barbour").etiqueta == ""
