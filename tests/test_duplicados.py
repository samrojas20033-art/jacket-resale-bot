"""Fase 6, paso A3: la misma chaqueta en dos fuentes se agrupa como posible duplicado."""

from hypothesis import given
from hypothesis import strategies as st

from nucleo.duplicados import Comparable, posibles_duplicados


def _c(
    identificador: str,
    fuente: str,
    titulo: str = "Barbour Beaufort wax jacket olive",
    marca: str = "Barbour",
    talla: str | None = "M",
) -> Comparable:
    return Comparable(identificador, fuente, marca, talla, titulo)


def test_el_mismo_titulo_en_dos_fuentes_se_agrupa() -> None:
    grupos = posibles_duplicados(
        [_c("a", "eBay"), _c("b", "grailed.com", "BARBOUR Beaufort Jacket, Olive Wax - M")]
    )
    assert grupos == (("a", "b"),)


def test_en_la_misma_fuente_no_es_duplicado() -> None:
    assert posibles_duplicados([_c("a", "eBay"), _c("b", "eBay")]) == ()


def test_otra_talla_otra_marca_u_otro_modelo_no_se_agrupan() -> None:
    base = _c("a", "eBay")
    for otro in (
        _c("b", "grailed.com", talla="L"),
        _c("b", "grailed.com", marca="Belstaff"),
        _c("b", "grailed.com", "Barbour Bedale quilted jacket navy"),
    ):
        assert posibles_duplicados([base, otro]) == ()


def test_sin_talla_confirmada_no_se_adivina() -> None:
    assert posibles_duplicados([_c("a", "eBay", talla=None), _c("b", "x.com", talla=None)]) == ()


def test_un_titulo_demasiado_generico_no_basta() -> None:
    generico = "Barbour jacket"
    assert posibles_duplicados([_c("a", "eBay", generico), _c("b", "x.com", generico)]) == ()


@given(st.permutations(["a", "b", "c", "d"]))
def test_el_orden_de_llegada_no_cambia_los_grupos(orden: list[str]) -> None:
    anuncios = {
        "a": _c("a", "eBay"),
        "b": _c("b", "grailed.com"),
        "c": _c("c", "poshmark.com"),
        "d": _c("d", "eBay", "Belstaff Trialmaster leather black", marca="Belstaff"),
    }
    assert posibles_duplicados([anuncios[i] for i in orden]) == (("a", "b", "c"),)
