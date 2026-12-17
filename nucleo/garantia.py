"""Garantía de eBay: 30 días desde que la chaqueta llegó al casillero (no a la casa)."""

from datetime import date, timedelta

DIAS_DE_GARANTIA = 30
DIAS_DE_AVISO = 5


def vence_la_garantia(llegada_al_casillero: date) -> date:
    return llegada_al_casillero + timedelta(days=DIAS_DE_GARANTIA)


def dias_de_garantia(llegada_al_casillero: date, hoy: date) -> int:
    """Días que quedan (negativo si ya venció)."""
    return (vence_la_garantia(llegada_al_casillero) - hoy).days


def avisar_garantia(llegada_al_casillero: date, hoy: date, *, revisada: bool) -> bool:
    """Con 5 días o menos y sin marcar «La revisé»."""
    return not revisada and 0 <= dias_de_garantia(llegada_al_casillero, hoy) <= DIAS_DE_AVISO
