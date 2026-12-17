"""Pruebas 5 a 8 del prompt: evaluación de anuncios, escalera de ofertas y contraofertas.

Contexto común: sales tax 7%, 4 lb, TRM 3.300, recargo 3%, venta $600.000, margen mínimo 60%,
oferta inicial 60%, subida 10 puntos, 3 intentos.
"""

from decimal import ROUND_HALF_UP, Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from nucleo.costos import (
    ParametrosCosto,
    calcular_costo,
    ganancia,
    margen,
    precio_maximo_exacto,
)
from nucleo.dinero import TRM, CentavosUSD, Pesos, ValorInvalidoError
from nucleo.ofertas import (
    Escalera,
    ParametrosOferta,
    escalera_ofertas,
    evaluar_anuncio,
    recomendar_contraoferta,
)

VENTA = Pesos(600000)
LIBRAS = Decimal(4)
ENVIO = CentavosUSD(1000)


def usd(dolares: int) -> CentavosUSD:
    return CentavosUSD(dolares * 100)


def costo_p(**cambios: object) -> ParametrosCosto:
    base: dict[str, object] = {
        "trm": TRM(Decimal(3300)),
        "recargo_tarjeta": Decimal("0.03"),
        "sales_tax": Decimal("0.07"),
        "margen_minimo": Decimal("0.60"),
    }
    base.update(cambios)
    return ParametrosCosto(**base)  # type: ignore[arg-type]


def oferta_p(**cambios: object) -> ParametrosOferta:
    base: dict[str, object] = {
        "inicial": Decimal("0.60"),
        "subida": Decimal("0.10"),
        "intentos": 3,
    }
    base.update(cambios)
    return ParametrosOferta(**base)  # type: ignore[arg-type]


def milesimas(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


# --- Prueba 5: evaluación ------------------------------------------------------------------


def test_5_anuncio_de_120_sin_mejor_oferta_queda_excluido() -> None:
    for tipo in ("comprar_ahora", "subasta"):
        evaluacion = evaluar_anuncio(usd(120), ENVIO, LIBRAS, VENTA, tipo, costo_p(), oferta_p())
        assert evaluacion.resultado == "excluida"
        assert milesimas(evaluacion.margen_lista) == Decimal("0.146")
        assert evaluacion.precio_evaluado == usd(120)


def test_5_anuncio_de_120_con_mejor_oferta_entra_solo_con_oferta() -> None:
    evaluacion = evaluar_anuncio(
        usd(120), ENVIO, LIBRAS, VENTA, "mejor_oferta", costo_p(), oferta_p()
    )
    assert evaluacion.resultado == "solo_con_oferta"
    assert evaluacion.precio_evaluado == usd(72)  # la oferta inicial: 60 % de USD 120
    assert evaluacion.costo.costo_cop == Pesos(349213)
    assert milesimas(evaluacion.margen_lista) == Decimal("0.146")


def test_anuncio_que_cabe_al_precio_de_lista_califica_sin_importar_el_tipo() -> None:
    for tipo in ("comprar_ahora", "subasta", "mejor_oferta"):
        evaluacion = evaluar_anuncio(usd(70), ENVIO, LIBRAS, VENTA, tipo, costo_p(), oferta_p())
        assert evaluacion.resultado == "califica"
        assert evaluacion.precio_evaluado == usd(70)


def test_mejor_oferta_que_no_cabe_ni_con_la_oferta_inicial_queda_excluida() -> None:
    # 60 % de USD 200 = USD 120: sigue por encima del precio máximo.
    evaluacion = evaluar_anuncio(
        usd(200), ENVIO, LIBRAS, VENTA, "mejor_oferta", costo_p(), oferta_p()
    )
    assert evaluacion.resultado == "excluida"


def test_precio_justo_en_el_maximo_califica_y_un_centavo_mas_no() -> None:
    # El precio máximo exacto es USD 79,0902...: 79,09 cabe y 79,10 no.
    p = costo_p()
    assert (
        evaluar_anuncio(CentavosUSD(7909), ENVIO, LIBRAS, VENTA, "subasta", p, oferta_p()).resultado
        == "califica"
    )
    assert (
        evaluar_anuncio(CentavosUSD(7910), ENVIO, LIBRAS, VENTA, "subasta", p, oferta_p()).resultado
        == "excluida"
    )


# --- Tope de costo máximo en la evaluación -------------------------------------------------


def test_costo_entre_el_tope_y_el_margen_alto_califica_marcado_supera_tu_tope() -> None:
    p = costo_p(costo_maximo=Pesos(500000))
    venta = Pesos(1000000)
    dentro = evaluar_anuncio(usd(120), CentavosUSD(0), LIBRAS, venta, "subasta", p, oferta_p())
    assert dentro.resultado == "califica"
    assert not dentro.supera_tope
    # USD 128 sin envío: costo ≈ $516.500, pasa de $500.000 pero deja más de 80 % de margen.
    supera = evaluar_anuncio(usd(128), CentavosUSD(0), LIBRAS, venta, "subasta", p, oferta_p())
    assert supera.resultado == "califica"
    assert supera.supera_tope
    assert 500000 < supera.costo.costo_cop.valor < 555556
    # USD 140 ya no deja 80 % de margen: se descarta.
    caro = evaluar_anuncio(usd(140), CentavosUSD(0), LIBRAS, venta, "subasta", p, oferta_p())
    assert caro.resultado == "excluida"


def test_con_mejor_oferta_el_tope_tambien_manda() -> None:
    p = costo_p(costo_maximo=Pesos(500000))
    # Lista USD 300 (no cabe); la oferta inicial de USD 180 tampoco cabe bajo el tope.
    evaluacion = evaluar_anuncio(
        usd(300), CentavosUSD(0), LIBRAS, Pesos(1000000), "mejor_oferta", p, oferta_p()
    )
    assert evaluacion.resultado == "excluida"


# --- Prueba 6: escalera --------------------------------------------------------------------


def test_6_escalera_de_72_y_79() -> None:
    escalera = escalera_ofertas(usd(120), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p())
    assert escalera == Escalera(escalones=(usd(72), usd(79)), comprar_a_lista=False)


def test_escalera_completa_cuando_todo_cabe() -> None:
    escalera = escalera_ofertas(usd(70), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p())
    assert escalera.escalones == (usd(42), usd(49), usd(56))
    assert not escalera.comprar_a_lista


def test_escalera_nunca_tiene_mas_escalones_que_los_intentos() -> None:
    uno = escalera_ofertas(usd(70), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p(intentos=3), 1)
    assert uno.escalones == (usd(42),)
    ninguno = escalera_ofertas(usd(70), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p(), 0)
    assert ninguno == Escalera(escalones=(), comprar_a_lista=False)


def test_escalon_que_llega_al_precio_de_lista_termina_y_sugiere_comprar_a_lista() -> None:
    escalera = escalera_ofertas(
        usd(60), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p(inicial=Decimal("0.90"))
    )
    assert escalera == Escalera(escalones=(usd(54),), comprar_a_lista=True)


def test_escalon_que_pasa_la_lista_pero_la_lista_no_cabe_se_reemplaza_por_el_maximo() -> None:
    escalera = escalera_ofertas(
        usd(100), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p(inicial=Decimal("1.00"))
    )
    assert escalera == Escalera(escalones=(usd(79),), comprar_a_lista=False)


def test_primer_escalon_sobre_el_maximo_se_reemplaza_por_el_maximo() -> None:
    escalera = escalera_ofertas(usd(150), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p())
    assert escalera == Escalera(escalones=(usd(79),), comprar_a_lista=False)


def test_el_maximo_no_se_repite_si_ya_fue_un_escalon() -> None:
    escalera = escalera_ofertas(
        usd(120), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p(inicial=Decimal("0.66"))
    )
    assert escalera.escalones == (usd(79),)


def test_sin_precio_posible_no_hay_escalera() -> None:
    escalera = escalera_ofertas(usd(120), ENVIO, LIBRAS, Pesos(100000), costo_p(), oferta_p())
    assert escalera == Escalera(escalones=(), comprar_a_lista=False)


def test_las_ofertas_bajan_al_dolar_entero() -> None:
    # 60 % de USD 99,99 = 59,994: se ofrece USD 59, nunca USD 60.
    escalera = escalera_ofertas(
        CentavosUSD(9999), CentavosUSD(0), LIBRAS, VENTA, costo_p(), oferta_p()
    )
    assert escalera.escalones[0] == usd(59)


# --- Prueba 7: oferta aceptada -------------------------------------------------------------


def test_7_oferta_aceptada_de_72() -> None:
    costo = calcular_costo(usd(72), ENVIO, LIBRAS, costo_p())
    assert costo.costo_cop == Pesos(349213)
    assert ganancia(VENTA, costo) == Pesos(250787)
    assert milesimas(margen(VENTA, costo)) == Decimal("0.718")


# --- Prueba 8: contraofertas ---------------------------------------------------------------


def test_8_contraoferta_de_85_no_se_acepta_y_se_contraoferta_con_79() -> None:
    recomendacion = recomendar_contraoferta(
        usd(85), ENVIO, LIBRAS, VENTA, costo_p(), intentos_restantes=2, ya_ofrecio_maximo=False
    )
    assert recomendacion.accion == "contraofertar"
    assert recomendacion.monto == usd(79)
    assert milesimas(recomendacion.margen) == Decimal("0.513")


def test_contraoferta_que_deja_el_margen_se_acepta() -> None:
    for monto in (usd(72), CentavosUSD(7909)):
        recomendacion = recomendar_contraoferta(
            monto, ENVIO, LIBRAS, VENTA, costo_p(), intentos_restantes=0, ya_ofrecio_maximo=True
        )
        assert recomendacion.accion == "aceptar"
        assert recomendacion.monto == monto


def test_sin_intentos_se_descarta() -> None:
    recomendacion = recomendar_contraoferta(
        usd(85), ENVIO, LIBRAS, VENTA, costo_p(), intentos_restantes=0, ya_ofrecio_maximo=False
    )
    assert recomendacion.accion == "descartar"
    assert recomendacion.monto is None


def test_si_ya_ofrecio_el_maximo_se_descarta() -> None:
    recomendacion = recomendar_contraoferta(
        usd(85), ENVIO, LIBRAS, VENTA, costo_p(), intentos_restantes=2, ya_ofrecio_maximo=True
    )
    assert recomendacion.accion == "descartar"


def test_si_el_maximo_no_es_posible_se_descarta_en_vez_de_contraofertar_cero() -> None:
    recomendacion = recomendar_contraoferta(
        usd(85),
        ENVIO,
        LIBRAS,
        Pesos(100000),
        costo_p(),
        intentos_restantes=2,
        ya_ofrecio_maximo=False,
    )
    assert recomendacion.accion == "descartar"


# --- Parámetros ----------------------------------------------------------------------------


def test_parametros_de_oferta_invalidos() -> None:
    with pytest.raises(ValorInvalidoError):
        oferta_p(inicial=Decimal(0))
    with pytest.raises(ValorInvalidoError):
        oferta_p(inicial=Decimal("1.5"))
    with pytest.raises(ValorInvalidoError):
        oferta_p(subida=Decimal("-0.1"))
    with pytest.raises(ValorInvalidoError):
        oferta_p(intentos=-1)
    with pytest.raises(TypeError):
        oferta_p(inicial=0.6)
    with pytest.raises(TypeError):
        oferta_p(intentos=2.5)
    with pytest.raises(ValorInvalidoError):
        escalera_ofertas(usd(70), ENVIO, LIBRAS, VENTA, costo_p(), oferta_p(), -1)


# --- Prueba 43 (parte de ofertas): ninguna oferta supera el precio máximo ------------------


@pytest.mark.lento
@settings(max_examples=3000, deadline=None)
@given(
    lista=st.integers(min_value=100, max_value=100_000),
    envio=st.integers(min_value=0, max_value=5000),
    venta=st.integers(min_value=100_000, max_value=3_000_000),
    libras=st.decimals(min_value=Decimal("0.1"), max_value=Decimal(12), places=1),
    inicial=st.decimals(min_value=Decimal("0.1"), max_value=Decimal(1), places=2),
    subida=st.decimals(min_value=Decimal(0), max_value=Decimal("0.5"), places=2),
    intentos=st.integers(min_value=0, max_value=6),
    tope=st.one_of(st.none(), st.integers(min_value=100_000, max_value=800_000)),
)
def test_43_ninguna_oferta_sugerida_supera_el_precio_maximo(
    lista: int,
    envio: int,
    venta: int,
    libras: Decimal,
    inicial: Decimal,
    subida: Decimal,
    intentos: int,
    tope: int | None,
) -> None:
    parametros = costo_p(costo_maximo=None if tope is None else Pesos(tope))
    escalera = escalera_ofertas(
        CentavosUSD(lista),
        CentavosUSD(envio),
        libras,
        Pesos(venta),
        parametros,
        oferta_p(inicial=inicial, subida=subida, intentos=intentos),
    )
    maximo = precio_maximo_exacto(Pesos(venta), CentavosUSD(envio), libras, parametros)
    assert len(escalera.escalones) <= intentos
    for escalon in escalera.escalones:
        assert escalon.valor % 100 == 0  # dólares enteros
        assert Decimal(escalon.valor) / 100 <= maximo
    assert list(escalera.escalones) == sorted(set(escalera.escalones))  # crecen, sin repetir
    if escalera.comprar_a_lista:
        assert Decimal(lista) / 100 <= maximo
