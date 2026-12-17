"""Máquina de estados de la sección 7 (prueba 56, parte del núcleo)."""

import itertools
from datetime import UTC, datetime, timedelta

import pytest

from nucleo.estados import (
    CambioNoPermitidoError,
    Estado,
    exigir_cambio,
    nombre,
    proximo_paso,
    puede_cambiar,
    todavia_puede_comprarse,
)

E = Estado


@pytest.mark.parametrize(
    ("actual", "nuevo"),
    [
        (E.DESPACHADA, E.VENDIDA),
        (E.DESCARTADA, E.PUBLICADA),
        (E.EN_CAMINO_CASILLERO, E.DESPACHADA),
        (E.EN_CAMINO_CASILLERO, E.VENDIDA),
        (E.CANDIDATA, E.EN_INVENTARIO),
        (E.VENDIDA, E.CON_PROBLEMA),
        (E.CANDIDATA, E.CON_PROBLEMA),
        (E.PERDIDA, E.COMPRADA),
        (E.REEMBOLSADA, E.EN_INVENTARIO),
        (E.PUBLICADA, E.PUBLICADA),
    ],
)
def test_56_no_hay_saltos_sin_sentido(actual: Estado, nuevo: Estado) -> None:
    assert not puede_cambiar(actual, nuevo)
    with pytest.raises(CambioNoPermitidoError) as error:
        exigir_cambio(actual, nuevo)
    assert nombre(actual) in str(error.value)
    assert nombre(nuevo) in str(error.value)


@pytest.mark.parametrize(
    "camino",
    [
        (E.CANDIDATA, E.COMPRADA, E.EN_CAMINO_CASILLERO, E.EN_CASILLERO, E.DESPACHADA),
        (E.DESPACHADA, E.EN_INVENTARIO, E.PUBLICADA, E.VENDIDA, E.EN_INVENTARIO, E.VENDIDA),
        (E.CANDIDATA, E.OFERTA_PENDIENTE, E.CONTRAOFERTA, E.OFERTA_PENDIENTE, E.COMPRADA),
        (E.CANDIDATA, E.OFERTA_PENDIENTE, E.CANDIDATA, E.DESCARTADA),
        (E.CANDIDATA, E.CONTRAOFERTA, E.COMPRADA),
        (E.CANDIDATA, E.PUJA_ACTIVA, E.PUJA_SUPERADA, E.PUJA_ACTIVA, E.COMPRADA),
        (E.CANDIDATA, E.PUJA_ACTIVA, E.PUJA_SUPERADA, E.PERDIDA),
        (E.CANDIDATA, E.YA_NO_DISPONIBLE, E.COMPRADA),
    ],
)
def test_56_los_caminos_de_la_seccion_7(camino: tuple[Estado, ...]) -> None:
    for actual, nuevo in itertools.pairwise(camino):
        exigir_cambio(actual, nuevo)


@pytest.mark.parametrize(
    "estado",
    [E.COMPRADA, E.EN_CAMINO_CASILLERO, E.EN_CASILLERO, E.DESPACHADA, E.EN_INVENTARIO, E.PUBLICADA],
)
def test_56_entre_comprada_y_publicada_puede_haber_un_problema(estado: Estado) -> None:
    exigir_cambio(estado, E.CON_PROBLEMA)
    exigir_cambio(E.CON_PROBLEMA, estado, antes_del_problema=estado)  # ajustada
    exigir_cambio(E.CON_PROBLEMA, E.REEMBOLSADA, antes_del_problema=estado)


def test_ajustada_vuelve_solo_al_estado_en_que_iba() -> None:
    with pytest.raises(CambioNoPermitidoError):
        exigir_cambio(E.CON_PROBLEMA, E.PUBLICADA, antes_del_problema=E.EN_CASILLERO)
    with pytest.raises(CambioNoPermitidoError):
        exigir_cambio(E.CON_PROBLEMA, E.EN_CASILLERO)
    with pytest.raises(CambioNoPermitidoError):
        exigir_cambio(E.CON_PROBLEMA, E.VENDIDA, antes_del_problema=E.VENDIDA)


def test_cada_estado_tiene_nombre_y_los_que_siguen_vivos_proximo_paso() -> None:
    terminados = {E.DESCARTADA, E.PERDIDA, E.REEMBOLSADA, E.VENDIDA}
    for estado in Estado:
        assert nombre(estado)
        assert bool(proximo_paso(estado)) == (estado not in terminados)


def test_comprar_un_anuncio_terminado_solo_durante_tres_dias() -> None:
    termino = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    assert todavia_puede_comprarse(termino, termino + timedelta(days=3))
    assert not todavia_puede_comprarse(termino, termino + timedelta(days=3, seconds=1))


def test_las_fechas_sin_zona_no_sirven() -> None:
    sin_zona = datetime(2026, 12, 1, 15, 0)  # noqa: DTZ001 - justo lo que se rechaza
    with pytest.raises(ValueError, match="zona"):
        todavia_puede_comprarse(sin_zona, datetime(2026, 12, 2, tzinfo=UTC))
