"""Fechas: se guardan en UTC con zona horaria y se muestran en hora de Bogotá.

La contabilidad usa la fecha de Bogotá (un movimiento de las 20:00 del 30 de noviembre en
Bogotá es de noviembre aunque en UTC ya sea 1 de diciembre). Nunca se aceptan fechas sin zona.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from nucleo.dinero import ValorInvalidoError

BOGOTA = ZoneInfo("America/Bogota")

Reloj = Callable[[], datetime]


def _exigir_zona(momento: datetime) -> datetime:
    if momento.tzinfo is None or momento.utcoffset() is None:
        raise ValueError("La fecha debe tener zona horaria")
    return momento


def a_utc(momento: datetime) -> datetime:
    """Convierte cualquier fecha con zona a UTC."""
    return _exigir_zona(momento).astimezone(UTC)


def a_bogota(momento: datetime) -> datetime:
    """Convierte cualquier fecha con zona a la hora de Bogotá."""
    return _exigir_zona(momento).astimezone(BOGOTA)


def fecha_bogota(momento: datetime) -> date:
    """El día calendario en Bogotá."""
    return a_bogota(momento).date()


def fecha_contable(momento: datetime) -> tuple[int, int]:
    """(año, mes) de Bogotá: el mes al que pertenece un movimiento para la contabilidad."""
    local = fecha_bogota(momento)
    return local.year, local.month


@dataclass(frozen=True, slots=True, order=True)
class Mes:
    """Un mes del calendario de Bogotá, para los reportes y el cierre."""

    anio: int
    mes: int

    def __post_init__(self) -> None:
        if not 1 <= self.mes <= 12:
            raise ValorInvalidoError(f"No existe el mes {self.mes}")

    @classmethod
    def de(cls, dia: date) -> Mes:
        return cls(dia.year, dia.month)

    @property
    def primer_dia(self) -> date:
        return date(self.anio, self.mes, 1)

    @property
    def ultimo_dia(self) -> date:
        return self.siguiente.primer_dia - timedelta(days=1)

    @property
    def siguiente(self) -> Mes:
        return Mes(self.anio + 1, 1) if self.mes == 12 else Mes(self.anio, self.mes + 1)

    @property
    def anterior(self) -> Mes:
        return Mes(self.anio - 1, 12) if self.mes == 1 else Mes(self.anio, self.mes - 1)

    def contiene(self, dia: date) -> bool:
        return Mes.de(dia) == self

    @staticmethod
    def rango(desde: Mes, hasta: Mes) -> list[Mes]:
        """Los meses entre los dos, incluidos; vacío si están al revés."""
        meses: list[Mes] = []
        actual = desde
        while actual <= hasta:
            meses.append(actual)
            actual = actual.siguiente
        return meses


def ahora_utc(reloj: Reloj | None = None) -> datetime:
    """La hora actual en UTC. Las pruebas pasan un reloj fijo."""
    momento = reloj() if reloj is not None else datetime.now(UTC)
    return a_utc(momento)


def momento_del_dia(dia: date, ahora: datetime) -> datetime:
    """El momento con el que se contabiliza algo del día `dia`: si es hoy, `ahora`; si no, el
    mediodía de Bogotá de ese día."""
    if dia == fecha_bogota(ahora):
        return a_utc(ahora)
    return a_utc(datetime.combine(dia, time(12), BOGOTA))


def hasta_texto_iso(momento: datetime) -> str:
    """Texto ISO 8601 en UTC, para guardar."""
    return a_utc(momento).isoformat()


def desde_texto_iso(texto: str) -> datetime:
    """Lee un texto ISO 8601 con zona y lo devuelve en UTC."""
    return a_utc(datetime.fromisoformat(texto))
