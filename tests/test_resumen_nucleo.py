"""Las cuentas de «Resumen»."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nucleo import resumen
from nucleo.dinero import CentavosUSD, Pesos, ValorInvalidoError
from nucleo.negociacion import Evento, Tipo
from nucleo.resumen import Ofertada, Vendida
from nucleo.ventas import Canal, MedioPago

_HOY = date(2026, 12, 4)
_ACTUAL = Decimal("0.60")


def _vendida(
    marca: str = "Barbour",
    *,
    modelo: str | None = None,
    canal: Canal = Canal.INSTAGRAM,
    medio: MedioPago = MedioPago.NEQUI,
    precio: int = 700_000,
    ganancia: int = 300_000,
    invertido: str = "0.75",
    dias: int = 30,
) -> Vendida:
    return Vendida(
        marca,
        modelo,
        canal,
        medio,
        Pesos(precio),
        Pesos(ganancia),
        Decimal(ganancia) / precio,
        Decimal(invertido),
        dias,
    )


def test_sin_ventas_no_hay_promedios() -> None:
    r = resumen.ventas([])
    assert (r.cuantas, r.vendido, r.ganancia) == (0, Pesos(0), Pesos(0))
    assert r.dias_de_rotacion is None
    assert r.margen_sobre_la_venta is None
    assert r.margen_sobre_lo_invertido is None


def test_rotacion_y_margen_son_promedios_por_chaqueta() -> None:
    r = resumen.ventas(
        [
            _vendida(precio=1_000_000, ganancia=500_000, invertido="1.00", dias=20),
            _vendida(precio=500_000, ganancia=-50_000, invertido="-0.10", dias=25),
            _vendida(precio=500_000, ganancia=100_000, invertido="0.30", dias=25),
        ]
    )
    assert (r.cuantas, r.vendido, r.ganancia) == (3, Pesos(2_000_000), Pesos(550_000))
    assert r.dias_de_rotacion == Decimal("23.3")
    assert r.margen_sobre_lo_invertido == Decimal("0.40")
    assert r.margen_sobre_la_venta == Decimal("0.20")  # (0,5 − 0,1 + 0,2) ÷ 3


def test_marcas_y_modelos_salen_por_lo_que_han_dejado() -> None:
    vendidas = [
        _vendida("Barbour", modelo="Bedale", ganancia=200_000, invertido="0.40"),
        _vendida("Barbour", ganancia=100_000, invertido="0.20"),
        _vendida("Burberry", modelo="Bedale", ganancia=400_000, invertido="0.90"),
    ]
    marcas = resumen.marcas_rentables(vendidas)
    assert [(g.que, g.cuantas, g.ganancia) for g in marcas] == [
        ("Burberry", 1, Pesos(400_000)),
        ("Barbour", 2, Pesos(300_000)),
    ]
    assert marcas[1].margen_sobre_lo_invertido == Decimal("0.30")
    # Dos modelos con el mismo nombre de marcas distintas no se mezclan, y sin modelo no entra.
    assert [g.que for g in resumen.modelos_rentables(vendidas)] == [
        ("Burberry", "Bedale"),
        ("Barbour", "Bedale"),
    ]


def test_canales_y_medios_salen_por_lo_vendido() -> None:
    vendidas = [
        _vendida(canal=Canal.WHATSAPP, medio=MedioPago.EFECTIVO, precio=500_000),
        _vendida(canal=Canal.INSTAGRAM, medio=MedioPago.NEQUI, precio=800_000),
        _vendida(canal=Canal.WHATSAPP, medio=MedioPago.NEQUI, precio=600_000),
    ]
    assert [(g.que, g.cuantas, g.vendido) for g in resumen.por_canal(vendidas)] == [
        (Canal.WHATSAPP, 2, Pesos(1_100_000)),
        (Canal.INSTAGRAM, 1, Pesos(800_000)),
    ]
    assert [(g.que, g.vendido) for g in resumen.por_medio(vendidas)] == [
        (MedioPago.NEQUI, Pesos(1_400_000)),
        (MedioPago.EFECTIVO, Pesos(500_000)),
    ]


def test_antiguedad_en_los_cuatro_tramos() -> None:
    piezas = [(d, Pesos(1_000)) for d in (0, 14, 15, 30, 31, 45, 46, 400)]
    tramos = resumen.antiguedad(piezas)
    assert [(t.desde, t.hasta, t.cuantas) for t in tramos] == [
        (0, 14, 2),
        (15, 30, 2),
        (31, 45, 2),
        (46, None, 2),
    ]


@given(st.lists(st.tuples(st.integers(0, 500), st.integers(0, 10**7)), max_size=30))
def test_antiguedad_no_pierde_ni_repite_plata(piezas: list[tuple[int, int]]) -> None:
    tramos = resumen.antiguedad([(d, Pesos(c)) for d, c in piezas])
    assert sum(t.cuantas for t in tramos) == len(piezas)
    assert sum(t.costo.valor for t in tramos) == sum(c for _, c in piezas)


def test_antiguedad_rechaza_dias_negativos() -> None:
    with pytest.raises(ValorInvalidoError):
        resumen.antiguedad([(-1, Pesos(1))])


def test_venta_probable_baja_si_el_publicado_ya_bajo() -> None:
    assert resumen.venta_probable(Pesos(700_000), None) == Pesos(700_000)
    assert resumen.venta_probable(Pesos(700_000), Pesos(800_000)) == Pesos(700_000)
    assert resumen.venta_probable(Pesos(700_000), Pesos(650_000)) == Pesos(650_000)
    assert resumen.venta_probable(None, Pesos(650_000)) == Pesos(650_000)
    assert resumen.venta_probable(None, None) is None


@pytest.mark.parametrize(
    ("ofertados", "aceptadas", "sugerida"),
    [(12, 7, Decimal("0.55")), (12, 1, Decimal("0.65")), (9, 9, None)],
)
def test_26_aprendizaje_de_ofertas(
    ofertados: int, aceptadas: int, sugerida: Decimal | None
) -> None:
    assert resumen.sugerir_oferta_inicial(ofertados, aceptadas, _ACTUAL, 10) == sugerida


@pytest.mark.parametrize(
    ("aceptadas", "actual", "sugerida"),
    [
        (5, "0.60", None),  # justo 50 %: no es más
        (1, "0.60", None),  # justo 10 %: no es menos
        (10, "0.42", "0.40"),
        (10, "0.40", None),
        (10, "0.30", None),  # ya está por debajo: no se sugiere subirla por aceptar mucho
        (0, "0.78", "0.80"),
        (0, "0.80", None),
        (0, "0.90", None),
        (10, "0.90", "0.80"),
    ],
)
def test_la_sugerencia_respeta_los_limites(
    aceptadas: int, actual: str, sugerida: str | None
) -> None:
    resultado = resumen.sugerir_oferta_inicial(10, aceptadas, Decimal(actual), 10)
    assert resultado == (None if sugerida is None else Decimal(sugerida))


def _ofertada(*pasos: tuple[Tipo, int | None], hace: int = 1, lista: int = 100_00) -> Ofertada:
    return Ofertada(
        _HOY - timedelta(days=hace),
        CentavosUSD(lista),
        tuple(Evento(t, None if m is None else CentavosUSD(m)) for t, m in pasos),
    )


def test_ofertas_aceptadas_y_a_que_precio() -> None:
    r = resumen.ofertas(
        [
            _ofertada((Tipo.OFERTA, 60_00), (Tipo.ACEPTADA, 60_00)),
            # Se aceptó después de una contraoferta: es trato, pero no del primer escalón.
            _ofertada(
                (Tipo.OFERTA, 60_00), (Tipo.CONTRAOFERTA_VENDEDOR, 80_00), (Tipo.ACEPTADA, 80_00)
            ),
            _ofertada((Tipo.OFERTA, 60_00), (Tipo.RECHAZADA, None)),
            _ofertada((Tipo.OFERTA, 60_00)),
            # Vieja: cuenta en el total, no en la ventana del aprendizaje.
            _ofertada((Tipo.OFERTA, 40_00), (Tipo.ACEPTADA, 40_00), hace=90),
        ],
        _HOY,
        actual=_ACTUAL,
        minimo=10,
        dias=90,
    )
    assert (r.cuantas, r.aceptadas) == (5, 3)
    assert r.precio_sobre_lista == Decimal("0.60")
    assert (r.recientes, r.primera_aceptada, r.sugerida) == (4, 1, None)


def test_sin_ofertas() -> None:
    r = resumen.ofertas([], _HOY, actual=_ACTUAL, minimo=10, dias=90)
    assert (r.cuantas, r.aceptadas, r.precio_sobre_lista, r.sugerida) == (0, 0, None, None)


def test_datos_sin_sentido_se_rechazan() -> None:
    with pytest.raises(ValorInvalidoError):
        resumen.sugerir_oferta_inicial(3, 4, _ACTUAL, 1)
    with pytest.raises(ValorInvalidoError):
        resumen.ofertas(
            [_ofertada((Tipo.OFERTA, 1_00), lista=0)], _HOY, actual=_ACTUAL, minimo=1, dias=90
        )
