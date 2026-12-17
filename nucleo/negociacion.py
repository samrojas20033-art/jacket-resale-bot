"""Ofertas, contraofertas, pujas y descartes: qué se puede hacer y qué deja cada paso (sección 7).

Lo que pasa con una chaqueta antes de comprarla es una lista de pasos. «Aceptada» y «Ganada» no
cambian el estado: la chaqueta espera a que registres «La compré», y mientras tanto su plata sigue
apartada. Un error se anula con «Corregir», no con otro paso.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from nucleo.dinero import CentavosUSD, ValorInvalidoError
from nucleo.estados import Estado, nombre
from nucleo.fechas import a_utc
from nucleo.ofertas import Escalera


class Tipo(StrEnum):
    OFERTA = "oferta"
    CONTRAOFERTA_MIA = "contraoferta_mia"
    CONTRAOFERTA_VENDEDOR = "contraoferta_vendedor"  # también la que envía sin que yo ofertara
    ACEPTADA = "aceptada"
    RECHAZADA = "rechazada"
    VENCIDA = "vencida"
    PUJA = "puja"  # mi puja máxima
    SUPERADA = "superada"
    GANADA = "ganada"
    PERDIDA = "perdida"
    DESCARTE = "descarte"


_E = Estado
_T = Tipo

# Los que gastan uno de los intentos que da el anuncio.
_MIAS = frozenset({_T.OFERTA, _T.CONTRAOFERTA_MIA})
CON_MONTO = frozenset(
    {_T.OFERTA, _T.CONTRAOFERTA_MIA, _T.CONTRAOFERTA_VENDEDOR, _T.ACEPTADA, _T.PUJA, _T.GANADA}
)
_TRATO = frozenset({_T.ACEPTADA, _T.GANADA})
_SIN_ACUERDO = frozenset({_T.RECHAZADA, _T.VENCIDA})

_PERMITIDOS: dict[Estado, frozenset[Tipo]] = {
    _E.CANDIDATA: frozenset({_T.OFERTA, _T.CONTRAOFERTA_VENDEDOR, _T.PUJA, _T.DESCARTE}),
    _E.OFERTA_PENDIENTE: frozenset(
        {_T.ACEPTADA, _T.RECHAZADA, _T.VENCIDA, _T.CONTRAOFERTA_VENDEDOR}
    ),
    _E.CONTRAOFERTA: frozenset({_T.ACEPTADA, _T.CONTRAOFERTA_MIA, _T.VENCIDA, _T.DESCARTE}),
    _E.PUJA_ACTIVA: frozenset({_T.PUJA, _T.SUPERADA, _T.GANADA, _T.PERDIDA}),
    _E.PUJA_SUPERADA: frozenset({_T.PUJA, _T.PERDIDA}),
}

# Los que siempre llevan al mismo estado (los demás dependen de la situación o no lo cambian).
_DESTINO: dict[Tipo, Estado] = {
    _T.OFERTA: _E.OFERTA_PENDIENTE,
    _T.CONTRAOFERTA_MIA: _E.OFERTA_PENDIENTE,
    _T.CONTRAOFERTA_VENDEDOR: _E.CONTRAOFERTA,
    _T.PUJA: _E.PUJA_ACTIVA,
    _T.SUPERADA: _E.PUJA_SUPERADA,
    _T.PERDIDA: _E.PERDIDA,
    _T.DESCARTE: _E.DESCARTADA,
}


@dataclass(frozen=True, slots=True)
class Evento:
    """Un paso. `monto` es el ofrecido, pujado o pactado."""

    tipo: Tipo
    monto: CentavosUSD | None = None

    def __post_init__(self) -> None:
        if self.tipo in CON_MONTO and (self.monto is None or self.monto.valor <= 0):
            raise ValorInvalidoError("Escribe un monto mayor que cero")


def intentos_usados(historia: Sequence[Evento]) -> int:
    return sum(e.tipo in _MIAS for e in historia)


def intentos_restantes(historia: Sequence[Evento], intentos: int) -> int:
    return max(intentos - intentos_usados(historia), 0)


def trato_hecho(historia: Sequence[Evento]) -> bool:
    """Aceptada o ganada: solo falta «La compré»."""
    return bool(historia) and historia[-1].tipo in _TRATO


def estado_tras(
    estado: Estado, tipo: Tipo, historia: Sequence[Evento], *, intentos: int, activo: bool
) -> Estado | None:
    """El estado al que pasa la chaqueta con ese paso (`None`: sigue igual). `activo`: el anuncio
    sigue publicado. Rechaza lo que no se puede hacer."""
    if trato_hecho(historia):
        raise ValorInvalidoError("Ya hay un trato hecho: registra «La compré» o usa «Corregir»")
    if tipo not in _PERMITIDOS.get(estado, frozenset()):
        raise ValorInvalidoError(f"Eso no se puede hacer con una chaqueta en «{nombre(estado)}»")
    if tipo in _MIAS and not intentos_restantes(historia, intentos):
        raise ValorInvalidoError("Ya usaste todos los intentos de oferta de este anuncio")
    if tipo in _SIN_ACUERDO:
        if not activo:
            return _E.YA_NO_DISPONIBLE
        return _E.CANDIDATA if intentos_restantes(historia, intentos) else _E.DESCARTADA
    destino = _DESTINO.get(tipo)
    return None if destino is estado else destino


def monto_comprometido(estado: Estado, historia: Sequence[Evento]) -> CentavosUSD | None:
    """El precio del artículo que hay que tener apartado, si lo hay: lo pactado, mi oferta sin
    respuesta o mi puja máxima mientras no me superen. Una vez comprada ya no se aparta nada:
    esa plata está en la contabilidad."""
    if trato_hecho(historia):
        esperando = (_E.OFERTA_PENDIENTE, _E.CONTRAOFERTA, _E.PUJA_ACTIVA)
        return historia[-1].monto if estado in esperando else None
    if estado is _E.OFERTA_PENDIENTE:
        cuentan = _MIAS
    elif estado is _E.PUJA_ACTIVA:
        cuentan = frozenset({_T.PUJA})
    else:
        return None
    return next((e.monto for e in reversed(historia) if e.tipo in cuentan), None)


def ya_ofrecio(historia: Sequence[Evento], monto: CentavosUSD) -> bool:
    """Si alguna oferta mía ya llegó a ese monto."""
    return any(e.tipo in _MIAS and e.monto is not None and e.monto >= monto for e in historia)


def siguiente_oferta(escalera: Escalera, historia: Sequence[Evento]) -> CentavosUSD | None:
    return next((paso for paso in escalera.escalones if not ya_ofrecio(historia, paso)), None)


def vencimiento(desde: datetime, horas: int, cierre: datetime | None = None) -> datetime:
    """Hasta cuándo vale una oferta: su plazo, o antes si el anuncio termina."""
    if horas <= 0:
        raise ValorInvalidoError("El plazo debe ser de al menos una hora")
    hasta = a_utc(desde) + timedelta(hours=horas)
    if cierre is None:
        return hasta
    if a_utc(cierre) <= a_utc(desde):
        raise ValorInvalidoError("Ese anuncio ya terminó")
    return min(hasta, a_utc(cierre))
