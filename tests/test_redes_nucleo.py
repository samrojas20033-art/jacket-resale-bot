"""Fase 5, paso A1: estados de las publicaciones de Facebook e Instagram (sección 7)."""

import pytest

from nucleo import redes
from nucleo.redes import CambioNoPermitidoError, EstadoRed, Red

_S = EstadoRed

PERMITIDOS = {
    (_S.BORRADOR, _S.LISTO),
    (_S.BORRADOR, _S.CERRADO),
    (_S.LISTO, _S.PUBLICADO),
    (_S.LISTO, _S.CERRADO),
    (_S.PUBLICADO, _S.ACTUALIZADO),
    (_S.PUBLICADO, _S.CERRADO),
    (_S.ACTUALIZADO, _S.ACTUALIZADO),
    (_S.ACTUALIZADO, _S.CERRADO),
}


@pytest.mark.parametrize("actual", list(EstadoRed))
@pytest.mark.parametrize("nuevo", list(EstadoRed))
def test_solo_se_permiten_los_cambios_del_flujo(actual: EstadoRed, nuevo: EstadoRed) -> None:
    assert redes.puede_cambiar(actual, nuevo) is ((actual, nuevo) in PERMITIDOS)


def test_no_se_publica_sin_pasar_por_listo() -> None:
    with pytest.raises(CambioNoPermitidoError, match=r"Borrador.*Publicado"):
        redes.exigir_cambio(_S.BORRADOR, _S.PUBLICADO)


def test_una_cerrada_no_vuelve_sola() -> None:
    for nuevo in EstadoRed:
        assert not redes.puede_cambiar(_S.CERRADO, nuevo)
    assert redes.puede_reabrirse(_S.CERRADO)
    assert not redes.puede_reabrirse(_S.LISTO)


def test_cada_estado_abierto_dice_su_proximo_paso() -> None:
    for estado in redes.ABIERTOS:
        assert redes.proximo_paso(estado)
    assert redes.proximo_paso(_S.CERRADO) == ""


def test_las_dos_redes_tienen_nombre() -> None:
    assert [redes.nombre_de_la_red(r) for r in redes.REDES] == ["Facebook", "Instagram"]
    assert set(redes.REDES) == set(Red)
