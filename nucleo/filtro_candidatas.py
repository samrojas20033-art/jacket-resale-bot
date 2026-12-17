"""Los filtros de la pantalla Candidatas: qué chaquetas se muestran.

Dentro de un mismo filtro basta una de las opciones elegidas; entre filtros distintos deben
cumplirse todos. Lo que no se sabe de una chaqueta (por ejemplo, el precio de un anuncio sin
actualizar) no cumple el filtro que lo pide.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from nucleo.dinero import CentavosUSD, ValorInvalidoError
from nucleo.marcas import normalizar_nombre

_PORCENTAJE = re.compile(r"[0-9]{1,5}(?:[.,][0-9]{1,2})?")


@dataclass(frozen=True, slots=True)
class Rasgos:
    """Lo que se puede filtrar de una chaqueta. `None`: no se sabe."""

    marca: str | None
    fuente: str
    tipo_compra: str | None = None
    talla: str | None = None
    tipo_chaqueta: str | None = None
    condicion: str | None = None
    margen: Decimal | None = None  # fracción: 0,6 = 60 %
    precio: CentavosUSD | None = None  # el del anuncio, sin envío


@dataclass(frozen=True, slots=True)
class FiltroCandidatas:
    """Lo elegido en pantalla. Vacío o `None`: ese filtro no se aplica. `marcas` y `tallas` van
    como las deja `clave`."""

    marcas: frozenset[str] = frozenset()
    fuentes: frozenset[str] = frozenset()
    tipos_compra: frozenset[str] = frozenset()
    tallas: frozenset[str] = frozenset()
    tipos_chaqueta: frozenset[str] = frozenset()
    condiciones: frozenset[str] = frozenset()
    margen_minimo: Decimal | None = None
    precio_maximo: CentavosUSD | None = None

    @property
    def activo(self) -> bool:
        return self != FiltroCandidatas()


def clave(texto: str) -> str:
    """Una marca o una talla para comparar: sin mayúsculas, acentos, espacios ni signos."""
    return normalizar_nombre(texto) or texto.strip().casefold()


def _entre(elegidas: frozenset[str], valor: str | None) -> bool:
    return not elegidas or (valor is not None and valor in elegidas)


def cumple(filtro: FiltroCandidatas, rasgos: Rasgos) -> bool:
    marca = None if rasgos.marca is None else clave(rasgos.marca)
    talla = None if rasgos.talla is None else clave(rasgos.talla)
    elegidos = (
        (filtro.marcas, marca),
        (filtro.fuentes, rasgos.fuente),
        (filtro.tipos_compra, rasgos.tipo_compra),
        (filtro.tallas, talla),
        (filtro.tipos_chaqueta, rasgos.tipo_chaqueta),
        (filtro.condiciones, rasgos.condicion),
    )
    if not all(_entre(opciones, valor) for opciones, valor in elegidos):
        return False
    if filtro.margen_minimo is not None and (
        rasgos.margen is None or rasgos.margen < filtro.margen_minimo
    ):
        return False
    return filtro.precio_maximo is None or (
        rasgos.precio is not None and rasgos.precio.valor <= filtro.precio_maximo.valor
    )


def leer_margen_minimo(texto: str) -> Decimal | None:
    """«60», «62,5 %» o «62.5» como fracción. Vacío: sin filtro."""
    limpio = texto.strip().removesuffix("%").strip()
    if not limpio:
        return None
    if _PORCENTAJE.fullmatch(limpio) is None:
        raise ValorInvalidoError(f"No entiendo este porcentaje: {texto!r}")
    return Decimal(limpio.replace(",", ".")) / Decimal(100)
