"""Lo común a toda fuente de anuncios: quién es, en qué situación está y qué entrega.

Una fuente solo se lee si está **activa**. Sin nada anotado queda en pausa, y las que el bot tiene
vetadas siguen excluidas aunque un archivo diga otra cosa.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from nucleo.dinero import CentavosUSD
from nucleo.filtros import CondicionAnuncio

REVISAR_ENVIO = "No dice cuánto cuesta el envío: usé el de siempre."
REVISAR_CONDICION = "No es clara la condición: la tomé como usada."

_CON_ETIQUETAS = re.compile(r"\b(b?nwt|new with (the )?(original )?tags)\b")
_SIN_ETIQUETAS = re.compile(r"\b(b?nwot|new without (the )?tags)\b")
_USADA = re.compile(r"\b(used|pre[- ]?owned|preloved|pre[- ]loved|gently worn|vintage)\b")


class EstadoFuente(StrEnum):
    ACTIVA = "activa"
    EXCLUIDA = "excluida"  # no se puede leer: el motivo dice por qué
    PAUSADA = "pausada"  # apagada por ti, o todavía sin verificar


@dataclass(frozen=True, slots=True)
class Situacion:
    estado: EstadoFuente
    motivo: str = ""


@dataclass(frozen=True, slots=True)
class Ficha:
    nombre: str
    dominios: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AnuncioDeFuente:
    """Un anuncio tal como llega. Son textos de afuera: quien los muestre debe escaparlos.
    Nada del vendedor."""

    id_externo: str
    titulo: str
    url: str
    precio: CentavosUSD
    envio: CentavosUSD | None = None  # nada: la fuente no lo informa
    talla: str | None = None
    condicion: str = ""  # el texto de la fuente; vacío si no dice
    fotos: tuple[str, ...] = ()
    marca: str = ""  # la que declara la fuente aparte del título; puede venir vacía o ser otra cosa


_COMO_ENTRA = " Entra solo por «Agregar por link»."
_PROHIBE = "Sus términos prohíben leerla con programas." + _COMO_ENTRA
_BLOQUEA = "Bloquea a los programas." + _COMO_ENTRA


@dataclass(frozen=True, slots=True)
class Plataforma:
    """Una plataforma grande que el bot nunca lee solo."""

    ficha: Ficha
    motivo: str


# Revisadas el 2026-12-07 (`docs/fase6_plataformas.md`).
PLATAFORMAS = (
    Plataforma(
        Ficha("Etsy", ("etsy.com",)),
        "Etsy solo da su conexión oficial a quien tiene una tienda ahí." + _COMO_ENTRA,
    ),
    Plataforma(Ficha("Grailed", ("grailed.com",)), _PROHIBE),
    Plataforma(Ficha("Poshmark", ("poshmark.com",)), _PROHIBE),
    Plataforma(Ficha("Mercari", ("mercari.com",)), _BLOQUEA),
    Plataforma(Ficha("Depop", ("depop.com",)), _BLOQUEA),
    Plataforma(Ficha("The RealReal", ("therealreal.com",)), _BLOQUEA),
    Plataforma(Ficha("Vestiaire Collective", ("vestiairecollective.com",)), _BLOQUEA),
    Plataforma(Ficha("ThredUp", ("thredup.com",)), _BLOQUEA),
)
# Dominio -> motivo. Mandan sobre cualquier archivo (`docs/fase6_ajustes.md`).
_VETADOS: Mapping[str, str] = {
    dominio: plataforma.motivo
    for plataforma in PLATAFORMAS
    for dominio in plataforma.ficha.dominios
}
_SIN_VERIFICAR = Situacion(EstadoFuente.PAUSADA, "Todavía no está verificado su permiso.")


def _motivo_del_veto(dominio: str) -> str | None:
    limpio = dominio.strip().rstrip(".").lower()
    for vetado, motivo in _VETADOS.items():
        if limpio == vetado or limpio.endswith(f".{vetado}"):
            return motivo
    return None


def envio_de(
    informado: CentavosUSD | None, por_defecto: CentavosUSD
) -> tuple[CentavosUSD, str | None]:
    """El envío con el que se calcula y, si hubo que suponerlo, qué revisar."""
    if informado is None:
        return por_defecto, REVISAR_ENVIO
    return informado, None


def leer_condicion(texto: str) -> tuple[CondicionAnuncio, str | None]:
    """La condición según el texto del anuncio. Ante la duda o la contradicción, usada y a
    revisar."""
    limpio = " ".join(texto.lower().split())
    halladas: list[CondicionAnuncio] = []
    if _CON_ETIQUETAS.search(limpio):
        halladas.append("nueva_con_etiquetas")
    if _SIN_ETIQUETAS.search(limpio):
        halladas.append("nueva_sin_etiquetas")
    if _USADA.search(limpio):
        halladas.append("usada")
    if len(halladas) == 1:
        return halladas[0], None
    return "usada", REVISAR_CONDICION


def situacion_de(ficha: Ficha, anotado: Mapping[str, Situacion]) -> Situacion:
    for dominio in ficha.dominios:
        motivo = _motivo_del_veto(dominio)
        if motivo is not None:
            return Situacion(EstadoFuente.EXCLUIDA, motivo)
    return anotado.get(ficha.nombre, _SIN_VERIFICAR)
