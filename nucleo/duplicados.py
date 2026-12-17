"""La misma chaqueta publicada en dos fuentes: un aviso de «posible duplicado», nunca una certeza.

Se agrupan las de igual marca y talla, de fuentes distintas, cuyos títulos comparten casi todas
las palabras que distinguen una chaqueta (modelo, color, material).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations

from nucleo.marcas import normalizar_nombre

_PALABRA = re.compile(r"[a-z0-9]+")
# Palabras que trae cualquier anuncio: no distinguen una chaqueta de otra.
_COMUNES = frozenset(
    _PALABRA.findall(
        "jacket coat mens men womens women size small medium large with without tags new used "
        "the a and for in of vintage authentic nwt nwot s m l xl"
    )
)
_MINIMO_DE_PALABRAS = 2
_PARECIDO = 0.75  # parte de las palabras que deben coincidir


@dataclass(frozen=True, slots=True)
class Comparable:
    id: str
    fuente: str
    marca: str
    talla: str | None  # nada: sin confirmar, no se compara
    titulo: str


def _palabras(anuncio: Comparable) -> frozenset[str]:
    de_la_marca = set(_PALABRA.findall(anuncio.marca.lower()))
    return frozenset(_PALABRA.findall(anuncio.titulo.lower())) - _COMUNES - de_la_marca


def _se_parecen(una: Comparable, otra: Comparable) -> bool:
    if una.fuente == otra.fuente or una.talla is None or una.talla != otra.talla:
        return False
    if normalizar_nombre(una.marca) != normalizar_nombre(otra.marca):
        return False
    a, b = _palabras(una), _palabras(otra)
    if min(len(a), len(b)) < _MINIMO_DE_PALABRAS:
        return False
    return len(a & b) / len(a | b) >= _PARECIDO


def posibles_duplicados(anuncios: Sequence[Comparable]) -> tuple[tuple[str, ...], ...]:
    """Los grupos de identificadores, siempre en el mismo orden."""
    grupo_de: dict[str, set[str]] = {a.id: {a.id} for a in anuncios}
    for una, otra in combinations(anuncios, 2):
        if grupo_de[una.id] is grupo_de[otra.id] or not _se_parecen(una, otra):
            continue
        juntos = grupo_de[una.id] | grupo_de[otra.id]
        for identificador in juntos:
            grupo_de[identificador] = juntos
    grupos = {tuple(sorted(g)) for g in grupo_de.values() if len(g) > 1}
    return tuple(sorted(grupos))
