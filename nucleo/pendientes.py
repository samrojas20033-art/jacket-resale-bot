"""Los pendientes de «Hoy»: qué es cada uno, qué tan urgente es y en qué orden salen.

La urgencia manda; dentro de la misma, primero lo que tiene la fecha más cercana (o más vieja) y
al final lo que no tiene fecha.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import IntEnum, StrEnum

from nucleo.dinero import CentavosUSD, Pesos

DIAS_PARA_CONFIRMAR_COBRO = 3  # desde la compra, para recordar un cobro todavía estimado
ULTIMO_DIA_PARA_CERRAR = 5  # el cierre del mes se hace del día 1 a este
DIAS_SIN_PUBLICAR = 2  # con más días en casa sin publicar, aparece
DIAS_DE_AVISO_DE_PLAZO = 2  # un plazo así de cerca ya es «pronto»
HORAS_SIN_SENALES = 1  # de la tarea de Windows
DIAS_DE_AVISO_DE_TIENDA = 7  # lo que dura el aviso de una tienda que se apagó sola


class Urgencia(IntEnum):
    """Mientras menor, más arriba."""

    YA = 0  # se vence hoy, ya se venció o hay plata en riesgo
    PRONTO = 1
    NORMAL = 2
    AVISO = 3  # para tener presente


class Tipo(StrEnum):
    # En el orden en que salen cuando empatan en urgencia y fecha.
    OFERTA = "oferta"
    CONTRAOFERTA = "contraoferta"
    SUBASTA = "subasta"
    PUJA_SUPERADA = "puja_superada"
    ANUNCIO_TERMINADO = "anuncio_terminado"
    FALTA_COMPRE = "falta_compre"
    CAJA_NEGATIVA = "caja_negativa"
    CAJA_BAJA = "caja_baja"
    GARANTIA = "garantia"
    REEMBOLSO = "reembolso"
    SALDO = "saldo"
    ATRASADO = "atrasado"
    LLEGO_AL_CASILLERO = "llego_al_casillero"
    LLEGO_A_BOGOTA = "llego_a_bogota"
    DESPACHAR = "despachar"
    PAGAR_ENVIO = "pagar_envio"
    CONFIRMAR_COBRO = "confirmar_cobro"
    GASTO_REPETIDO = "gasto_repetido"
    REVISAR = "revisar"
    SIN_FOTOS = "sin_fotos"
    REBAJA = "rebaja"
    LISTA_PARA_PUBLICAR = "lista_para_publicar"
    ACTUALIZAR_PUBLICACION = "actualizar_publicacion"
    SIN_PUBLICAR = "sin_publicar"
    SIN_VENDER = "sin_vender"
    CIERRE = "cierre"
    COBERTURA = "cobertura"
    TAREAS = "tareas"
    FUENTE = "fuente"
    TIENDA_APAGADA = "tienda_apagada"
    TRM_MANUAL = "trm_manual"


_ORDEN = {tipo: numero for numero, tipo in enumerate(Tipo)}


@dataclass(frozen=True, slots=True)
class Pendiente:
    tipo: Tipo
    urgencia: Urgencia
    titulo: str  # qué hay que hacer
    detalle: str  # sin montos: así «Ocultar montos» no depende del texto
    objetivo: str = ""  # la chaqueta, el grupo o la venta
    fecha: date | None = None
    monto: Pesos | CentavosUSD | None = None
    referencia: str = ""  # lo que además haga falta para actuar (el problema de un reembolso)

    @property
    def clave(self) -> str:
        return f"{self.tipo.value}::{self.objetivo}::{self.referencia}"


def urgencia_de_plazo(vence: date, hoy: date) -> Urgencia:
    """Para algo con fecha límite: hoy o vencido, ya; a dos días o menos, pronto."""
    quedan = (vence - hoy).days
    if quedan <= 0:
        return Urgencia.YA
    return Urgencia.PRONTO if quedan <= DIAS_DE_AVISO_DE_PLAZO else Urgencia.NORMAL


def ordenar(pendientes: Iterable[Pendiente]) -> tuple[Pendiente, ...]:
    return tuple(
        sorted(
            pendientes,
            key=lambda p: (p.urgencia, p.fecha or date.max, _ORDEN[p.tipo], p.objetivo),
        )
    )
