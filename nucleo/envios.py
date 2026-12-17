"""Envíos del casillero: estimados, reparto de lo pagado y fechas de llegada."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from nucleo.costos import ParametrosCosto, casillero_usd
from nucleo.dinero import (
    CentavosUSD,
    Pesos,
    ValorInvalidoError,
    a_pesos,
    redondear_peso,
    repartir,
)


@dataclass(frozen=True, slots=True)
class EnvioDeGrupo:
    """Estimado en dólares de mandar las chaquetas juntas o cada una por su lado."""

    juntas: CentavosUSD
    por_separado: CentavosUSD

    @property
    def ahorro(self) -> CentavosUSD:
        """Puede salir negativo si juntarlas cuesta más de lo que ahorra."""
        return self.por_separado - self.juntas


@dataclass(frozen=True, slots=True)
class PlazosEnvio:
    """Días de la sección 5."""

    hasta_casillero: int
    casillero_a_bogota: int
    aviso_atraso: int


@dataclass(frozen=True, slots=True)
class Llegada:
    al_casillero: date
    a_bogota: date


def envio_solo(libras: Decimal, parametros: ParametrosCosto) -> Pesos:
    """Lo que se estima pagar si la chaqueta viaja sola (el caso más caro)."""
    return a_pesos(casillero_usd(libras, parametros), parametros.trm, parametros.recargo_tarjeta)


def envio_de_un_grupo(
    libras: Sequence[Decimal],
    parametros: ParametrosCosto,
    costo_de_juntar: CentavosUSD = CentavosUSD(0),  # noqa: B008 - CentavosUSD es inmutable
) -> EnvioDeGrupo:
    """`6 + 3 × (libras del grupo redondeadas hacia arriba − 1) + costo de juntar`."""
    if not libras:
        raise ValorInvalidoError("El grupo no tiene chaquetas")
    juntas = casillero_usd(sum(libras, Decimal(0)), parametros)
    if len(libras) > 1:
        juntas += costo_de_juntar
    solas = sum(casillero_usd(x, parametros).valor for x in libras)
    return EnvioDeGrupo(juntas, CentavosUSD(solas))


def repartir_envio(
    total: Pesos, libras: Sequence[Decimal], *, por_peso: bool = True
) -> list[Pesos]:
    """Cada parte al peso; las partes suman exactamente lo pagado."""
    if total.valor < 0:
        raise ValorInvalidoError("El valor del envío no puede ser negativo")
    if any(x <= 0 for x in libras):
        raise ValorInvalidoError("El peso de cada chaqueta debe ser mayor que cero")
    pesos = list(libras) if por_peso else [Decimal(1)] * len(libras)
    return [Pesos(p) for p in repartir(total.valor, pesos)]


def llegada_estimada(compra: date, plazos: PlazosEnvio) -> Llegada:
    """`compra` es el día de Bogotá."""
    al_casillero = compra + timedelta(days=plazos.hasta_casillero)
    return Llegada(al_casillero, al_casillero + timedelta(days=plazos.casillero_a_bogota))


def va_atrasada(estimada: date, hoy: date, plazos: PlazosEnvio) -> bool:
    """Atrasada cuando pasan más días de aviso que los permitidos después de lo estimado."""
    return (hoy - estimada).days > plazos.aviso_atraso


# --- Lo que se ahorra y lo que se aprende ---

_ULTIMAS = 10
_DECIMA = Decimal("0.1")
_DIAS_DE_BODEGA_PARA_NO_ESPERAR = 2


def ahorro_real(solas: Sequence[Pesos], pagado: Pesos) -> Pesos:
    """`suma de lo que costaría cada una sola − total pagado`. Negativo: salió más caro."""
    return Pesos(sum(x.valor for x in solas)) - pagado


@dataclass(frozen=True, slots=True)
class EnCamino:
    """Una chaqueta que todavía no llega al casillero."""

    libras: Decimal
    llegada_estimada: date


class Motivo(StrEnum):
    AHORRA = "ahorra"
    NADA_EN_CAMINO = "nada_en_camino"
    NO_AHORRA = "no_ahorra"
    ESPERA_LARGA = "espera_larga"
    BODEGA = "bodega"


@dataclass(frozen=True, slots=True)
class Consejo:
    """Despachar ya o esperar a las que vienen en camino."""

    motivo: Motivo
    ahorro: CentavosUSD  # de mandar todo junto en vez de en dos envíos
    ahorro_por_chaqueta: CentavosUSD
    dias_de_espera: int  # lo que se demoraría la venta de las que ya están

    @property
    def esperar(self) -> bool:
        return self.motivo is Motivo.AHORRA


def sugerir_despacho(
    en_casillero: Sequence[Decimal],
    en_camino: Sequence[EnCamino],
    parametros: ParametrosCosto,
    *,
    hoy: date,
    espera_maxima: int,
    costo_de_juntar: CentavosUSD = CentavosUSD(0),  # noqa: B008 - CentavosUSD es inmutable
    dias_de_bodega_que_quedan: int | None = None,
) -> Consejo:
    """Esperar si juntar ahorra, las que vienen llegan dentro de `espera_maxima` días y a la
    bodega gratis (si tiene límite) le queda margen."""
    if not en_casillero:
        raise ValorInvalidoError("No hay chaquetas en el casillero")
    if not en_camino:
        return Consejo(Motivo.NADA_EN_CAMINO, CentavosUSD(0), CentavosUSD(0), 0)
    vienen = [x.libras for x in en_camino]

    def costo(libras: Sequence[Decimal]) -> CentavosUSD:
        return envio_de_un_grupo(libras, parametros, costo_de_juntar).juntas

    ahorro = costo(en_casillero) + costo(vienen) - costo([*en_casillero, *vienen])
    chaquetas = len(en_casillero) + len(vienen)
    por_chaqueta = CentavosUSD(redondear_peso(Decimal(ahorro.valor) / chaquetas))
    dias = max(0, (max(x.llegada_estimada for x in en_camino) - hoy).days)
    if ahorro.valor <= 0:
        motivo = Motivo.NO_AHORRA
    elif dias_de_bodega_que_quedan is not None and (
        dias_de_bodega_que_quedan <= max(dias, _DIAS_DE_BODEGA_PARA_NO_ESPERAR)
    ):
        motivo = Motivo.BODEGA
    elif dias > espera_maxima:
        motivo = Motivo.ESPERA_LARGA
    else:
        motivo = Motivo.AHORRA
    return Consejo(motivo, ahorro, por_chaqueta, dias)


def muestras_de_peso(
    tipos: Sequence[str | None], reales: Sequence[Decimal | None], *, total: Decimal | None
) -> list[tuple[str, Decimal]]:
    """Lo que un envío enseña sobre el peso de cada tipo: los pesos reales por chaqueta y, si
    no se pesaron una por una pero todas son del mismo tipo, el total repartido entre ellas."""
    if len(tipos) != len(reales):
        raise ValorInvalidoError("Cada chaqueta necesita su tipo y su peso")
    if any(x is not None for x in reales):
        return [(t, p) for t, p in zip(tipos, reales, strict=True) if t and p is not None]
    unicos = set(tipos)
    if total is None or len(unicos) != 1:
        return []
    tipo = next(iter(unicos))
    return [] if not tipo else [(tipo, total / len(tipos))] * len(tipos)


def peso_aprendido(muestras: Sequence[Decimal]) -> Decimal | None:
    """Promedio de las últimas 10 (`muestras` va de la más vieja a la más nueva), a la décima."""
    ultimas = muestras[-_ULTIMAS:]
    if not ultimas:
        return None
    promedio = sum(ultimas, Decimal(0)) / len(ultimas)
    return max(_DECIMA, promedio.quantize(_DECIMA, rounding=ROUND_HALF_UP))


def dias_aprendidos(muestras: Sequence[int]) -> int | None:
    """Promedio de los últimos 10 viajes reales, en días enteros."""
    ultimas = muestras[-_ULTIMAS:]
    if not ultimas:
        return None
    return redondear_peso(Decimal(sum(ultimas)) / len(ultimas))
