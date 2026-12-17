"""Fase 3, paso B1: reglas de ofertas, contraofertas y pujas (sección 7)."""

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo import negociacion as n
from nucleo.dinero import CentavosUSD, ValorInvalidoError
from nucleo.estados import Estado, puede_cambiar
from nucleo.negociacion import Evento, Tipo
from nucleo.ofertas import Escalera

E = Estado
AHORA = datetime(2026, 12, 5, 15, 0, tzinfo=UTC)


def _evento(tipo: Tipo, dolares: int | None = None) -> Evento:
    return Evento(tipo, None if dolares is None else CentavosUSD(dolares * 100))


def test_solo_mis_ofertas_gastan_intentos() -> None:
    historia = [
        _evento(Tipo.OFERTA, 60),
        _evento(Tipo.CONTRAOFERTA_VENDEDOR, 90),
        _evento(Tipo.CONTRAOFERTA_MIA, 75),
        _evento(Tipo.VENCIDA),
    ]
    assert n.intentos_usados(historia) == 2
    assert n.intentos_restantes(historia, 3) == 1
    assert n.intentos_restantes(historia, 1) == 0


def test_mi_oferta_vence_a_su_plazo_o_antes_si_el_anuncio_termina() -> None:
    assert n.vencimiento(AHORA, 24) == AHORA + timedelta(hours=24)
    cierre = AHORA + timedelta(hours=3)
    assert n.vencimiento(AHORA, 24, cierre) == cierre
    with pytest.raises(ValorInvalidoError):
        n.vencimiento(AHORA, 24, AHORA - timedelta(minutes=1))
    with pytest.raises(ValorInvalidoError):
        n.vencimiento(AHORA, 0)


@pytest.mark.parametrize(
    ("estado", "tipo", "nuevo"),
    [
        (E.CANDIDATA, Tipo.OFERTA, E.OFERTA_PENDIENTE),
        (E.CANDIDATA, Tipo.CONTRAOFERTA_VENDEDOR, E.CONTRAOFERTA),
        (E.CANDIDATA, Tipo.PUJA, E.PUJA_ACTIVA),
        (E.CANDIDATA, Tipo.DESCARTE, E.DESCARTADA),
        (E.OFERTA_PENDIENTE, Tipo.CONTRAOFERTA_VENDEDOR, E.CONTRAOFERTA),
        (E.CONTRAOFERTA, Tipo.CONTRAOFERTA_MIA, E.OFERTA_PENDIENTE),
        (E.CONTRAOFERTA, Tipo.DESCARTE, E.DESCARTADA),
        (E.PUJA_ACTIVA, Tipo.PUJA, None),  # subo mi puja máxima
        (E.PUJA_ACTIVA, Tipo.SUPERADA, E.PUJA_SUPERADA),
        (E.PUJA_SUPERADA, Tipo.PUJA, E.PUJA_ACTIVA),
        (E.PUJA_SUPERADA, Tipo.PERDIDA, E.PERDIDA),
        # Aceptada y ganada esperan «La compré»: la chaqueta no cambia todavía.
        (E.OFERTA_PENDIENTE, Tipo.ACEPTADA, None),
        (E.CONTRAOFERTA, Tipo.ACEPTADA, None),
        (E.PUJA_ACTIVA, Tipo.GANADA, None),
    ],
)
def test_que_estado_deja_cada_paso(estado: Estado, tipo: Tipo, nuevo: Estado | None) -> None:
    assert n.estado_tras(estado, tipo, [], intentos=3, activo=True) is nuevo


@pytest.mark.parametrize(
    ("quedan_usados", "activo", "nuevo"),
    [
        (1, True, E.CANDIDATA),
        (3, True, E.DESCARTADA),
        (1, False, E.YA_NO_DISPONIBLE),
        (3, False, E.YA_NO_DISPONIBLE),
    ],
)
@pytest.mark.parametrize("tipo", [Tipo.RECHAZADA, Tipo.VENCIDA])
def test_sin_acuerdo(tipo: Tipo, quedan_usados: int, activo: bool, nuevo: Estado) -> None:
    historia = [_evento(Tipo.OFERTA, 60)] * quedan_usados
    assert n.estado_tras(E.OFERTA_PENDIENTE, tipo, historia, intentos=3, activo=activo) is nuevo


def test_sin_intentos_no_se_oferta_ni_se_contraoferta() -> None:
    historia = [_evento(Tipo.OFERTA, 60)] * 3
    for estado, tipo in ((E.CANDIDATA, Tipo.OFERTA), (E.CONTRAOFERTA, Tipo.CONTRAOFERTA_MIA)):
        with pytest.raises(ValorInvalidoError, match="intentos"):
            n.estado_tras(estado, tipo, historia, intentos=3, activo=True)


@pytest.mark.parametrize(
    ("estado", "tipo"),
    [
        (E.CANDIDATA, Tipo.ACEPTADA),
        (E.OFERTA_PENDIENTE, Tipo.OFERTA),
        (E.OFERTA_PENDIENTE, Tipo.DESCARTE),
        (E.PUJA_SUPERADA, Tipo.GANADA),
        (E.DESCARTADA, Tipo.OFERTA),
        (E.EN_INVENTARIO, Tipo.PUJA),
    ],
)
def test_lo_que_no_se_puede(estado: Estado, tipo: Tipo) -> None:
    with pytest.raises(ValorInvalidoError):
        n.estado_tras(estado, tipo, [], intentos=3, activo=True)


@pytest.mark.parametrize("cierre", [Tipo.ACEPTADA, Tipo.GANADA])
def test_con_trato_hecho_solo_falta_la_compre(cierre: Tipo) -> None:
    estado = E.OFERTA_PENDIENTE if cierre is Tipo.ACEPTADA else E.PUJA_ACTIVA
    historia = [_evento(Tipo.OFERTA, 60), _evento(cierre, 60)]
    assert n.trato_hecho(historia)
    for tipo in Tipo:
        with pytest.raises(ValorInvalidoError, match="La compré"):
            n.estado_tras(estado, tipo, historia, intentos=3, activo=True)


@given(estado=st.sampled_from(Estado), tipo=st.sampled_from(Tipo), activo=st.booleans())
def test_nunca_propone_un_cambio_que_la_maquina_rechace(
    estado: Estado, tipo: Tipo, activo: bool
) -> None:
    try:
        nuevo = n.estado_tras(estado, tipo, [], intentos=3, activo=activo)
    except ValorInvalidoError:
        return
    assert nuevo is None or puede_cambiar(estado, nuevo)


@pytest.mark.parametrize(
    ("estado", "historia", "dolares"),
    [
        (E.OFERTA_PENDIENTE, [(Tipo.OFERTA, 72)], 72),
        (E.OFERTA_PENDIENTE, [(Tipo.OFERTA, 60), (Tipo.CONTRAOFERTA_MIA, 75)], 75),
        (E.CONTRAOFERTA, [(Tipo.OFERTA, 60), (Tipo.CONTRAOFERTA_VENDEDOR, 90)], None),
        (E.CONTRAOFERTA, [(Tipo.CONTRAOFERTA_VENDEDOR, 90), (Tipo.ACEPTADA, 90)], 90),
        (E.PUJA_ACTIVA, [(Tipo.PUJA, 60), (Tipo.PUJA, 72)], 72),
        (E.PUJA_ACTIVA, [(Tipo.PUJA, 72), (Tipo.GANADA, 65)], 65),
        (E.PUJA_SUPERADA, [(Tipo.PUJA, 72), (Tipo.SUPERADA, None)], None),
        (E.CANDIDATA, [(Tipo.OFERTA, 60), (Tipo.RECHAZADA, None)], None),
    ],
)
def test_cuanto_hay_que_tener_apartado(
    estado: Estado, historia: list[tuple[Tipo, int | None]], dolares: int | None
) -> None:
    monto = n.monto_comprometido(estado, [_evento(*paso) for paso in historia])
    assert monto == (None if dolares is None else CentavosUSD(dolares * 100))


def test_siguiente_oferta_es_el_primer_escalon_sobre_lo_ya_ofrecido() -> None:
    escalera = Escalera((CentavosUSD(7200), CentavosUSD(7900)), comprar_a_lista=False)
    assert n.siguiente_oferta(escalera, []) == CentavosUSD(7200)
    assert n.siguiente_oferta(escalera, [_evento(Tipo.OFERTA, 72)]) == CentavosUSD(7900)
    assert n.siguiente_oferta(escalera, [_evento(Tipo.OFERTA, 79)]) is None
    assert n.ya_ofrecio([_evento(Tipo.CONTRAOFERTA_MIA, 79)], CentavosUSD(7900))
    assert not n.ya_ofrecio([_evento(Tipo.CONTRAOFERTA_VENDEDOR, 99)], CentavosUSD(7900))


@pytest.mark.parametrize("tipo", [Tipo.OFERTA, Tipo.PUJA, Tipo.CONTRAOFERTA_VENDEDOR])
@pytest.mark.parametrize("monto", [None, CentavosUSD(0)])
def test_ofertas_y_pujas_llevan_monto(tipo: Tipo, monto: CentavosUSD | None) -> None:
    with pytest.raises(ValorInvalidoError):
        Evento(tipo, monto)
