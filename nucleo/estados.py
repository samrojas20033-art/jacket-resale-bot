"""Ciclo de vida de una chaqueta (sección 7): la única tabla de cambios de estado permitidos.

«Comprada» dura un instante: la compra la pasa enseguida a «En camino al casillero». «Aceptada»,
«Ganada», «Rechazada» y «Vencida» son resultados de una oferta o puja, no estados de la chaqueta.
«Ajustada» tampoco: la chaqueta vuelve al estado en que iba cuando se reportó el problema.
Anular un registro con «Corregir» no es un cambio de esta tabla: devuelve al estado anterior.
"""

from datetime import datetime, timedelta
from enum import StrEnum

from nucleo.dinero import ValorInvalidoError
from nucleo.fechas import a_utc

DIAS_PARA_COMPRAR_UN_TERMINADO = 3


class CambioNoPermitidoError(ValorInvalidoError):
    """La chaqueta no puede pasar de un estado al otro."""


class Estado(StrEnum):
    CANDIDATA = "candidata"
    DESCARTADA = "descartada"
    YA_NO_DISPONIBLE = "ya_no_disponible"
    OFERTA_PENDIENTE = "oferta_pendiente"
    CONTRAOFERTA = "contraoferta"
    PUJA_ACTIVA = "puja_activa"
    PUJA_SUPERADA = "puja_superada"
    PERDIDA = "perdida"
    COMPRADA = "comprada"
    EN_CAMINO_CASILLERO = "en_camino_casillero"
    EN_CASILLERO = "en_casillero"
    DESPACHADA = "despachada"
    EN_INVENTARIO = "en_inventario"
    PUBLICADA = "publicada"
    VENDIDA = "vendida"
    CON_PROBLEMA = "con_problema"
    REEMBOLSADA = "reembolsada"


_E = Estado

# Desde «Comprada» hasta «Publicada» puede reportarse un problema.
CON_PROBLEMA_POSIBLE = frozenset(
    {
        _E.COMPRADA,
        _E.EN_CAMINO_CASILLERO,
        _E.EN_CASILLERO,
        _E.DESPACHADA,
        _E.EN_INVENTARIO,
        _E.PUBLICADA,
    }
)

_CAMBIOS: dict[Estado, frozenset[Estado]] = {
    _E.CANDIDATA: frozenset(
        {
            _E.DESCARTADA,
            _E.YA_NO_DISPONIBLE,
            _E.OFERTA_PENDIENTE,
            _E.CONTRAOFERTA,  # el vendedor me envía una oferta sin que yo haya ofertado
            _E.PUJA_ACTIVA,
            _E.COMPRADA,
        }
    ),
    _E.DESCARTADA: frozenset(),
    _E.YA_NO_DISPONIBLE: frozenset({_E.COMPRADA}),
    _E.OFERTA_PENDIENTE: frozenset(
        {_E.COMPRADA, _E.CONTRAOFERTA, _E.CANDIDATA, _E.DESCARTADA, _E.YA_NO_DISPONIBLE}
    ),
    _E.CONTRAOFERTA: frozenset(
        {_E.COMPRADA, _E.OFERTA_PENDIENTE, _E.CANDIDATA, _E.DESCARTADA, _E.YA_NO_DISPONIBLE}
    ),
    _E.PUJA_ACTIVA: frozenset({_E.COMPRADA, _E.PERDIDA, _E.PUJA_SUPERADA}),
    _E.PUJA_SUPERADA: frozenset({_E.PUJA_ACTIVA, _E.PERDIDA}),
    _E.PERDIDA: frozenset(),
    _E.COMPRADA: frozenset({_E.EN_CAMINO_CASILLERO, _E.CON_PROBLEMA}),
    _E.EN_CAMINO_CASILLERO: frozenset({_E.EN_CASILLERO, _E.CON_PROBLEMA}),
    _E.EN_CASILLERO: frozenset({_E.DESPACHADA, _E.CON_PROBLEMA}),
    _E.DESPACHADA: frozenset({_E.EN_INVENTARIO, _E.CON_PROBLEMA}),
    _E.EN_INVENTARIO: frozenset({_E.PUBLICADA, _E.VENDIDA, _E.CON_PROBLEMA}),
    _E.PUBLICADA: frozenset({_E.VENDIDA, _E.CON_PROBLEMA}),
    _E.VENDIDA: frozenset({_E.EN_INVENTARIO}),  # el cliente la devolvió
    _E.CON_PROBLEMA: frozenset({_E.REEMBOLSADA}),  # o vuelve a donde iba (ajustada)
    _E.REEMBOLSADA: frozenset(),
}

_NOMBRES: dict[Estado, str] = {
    _E.CANDIDATA: "Candidata",
    _E.DESCARTADA: "Descartada",
    _E.YA_NO_DISPONIBLE: "Ya no disponible",
    _E.OFERTA_PENDIENTE: "Oferta pendiente",
    _E.CONTRAOFERTA: "Contraoferta",
    _E.PUJA_ACTIVA: "Puja activa",
    _E.PUJA_SUPERADA: "Puja superada",
    _E.PERDIDA: "Subasta perdida",
    _E.COMPRADA: "Comprada",
    _E.EN_CAMINO_CASILLERO: "En camino al casillero",
    _E.EN_CASILLERO: "En el casillero",
    _E.DESPACHADA: "Despachada a Colombia",
    _E.EN_INVENTARIO: "En inventario",
    _E.PUBLICADA: "Publicada",
    _E.VENDIDA: "Vendida",
    _E.CON_PROBLEMA: "Con problema",
    _E.REEMBOLSADA: "Reembolsada",
}

# Vacío: ya no queda nada por hacer con esa chaqueta.
_PROXIMOS: dict[Estado, str] = {
    _E.CANDIDATA: "Decidir: comprar, ofertar, pujar o descartar",
    _E.YA_NO_DISPONIBLE: "Si la alcanzaste a comprar, marca «La compré»",
    _E.OFERTA_PENDIENTE: "Marcar cómo respondió el vendedor",
    _E.CONTRAOFERTA: "Aceptar, contraofertar o descartar",
    _E.PUJA_ACTIVA: "Al cerrar la subasta, marcar si ganaste",
    _E.PUJA_SUPERADA: "Decidir si vuelves a pujar",
    _E.COMPRADA: "Registrar el envío al casillero",
    _E.EN_CAMINO_CASILLERO: "Marcar «Llegó al casillero»",
    _E.EN_CASILLERO: "Despachar su grupo",
    _E.DESPACHADA: "Marcar «Llegó a Bogotá»",
    _E.EN_INVENTARIO: "Revisarla y publicarla",
    _E.PUBLICADA: "Venderla (y aplicar las rebajas cuando toquen)",
    _E.CON_PROBLEMA: "Registrar cómo se resolvió",
}


def nombre(estado: Estado) -> str:
    return _NOMBRES[estado]


def proximo_paso(estado: Estado) -> str:
    return _PROXIMOS.get(estado, "")


_YA_COMPRADAS = CON_PROBLEMA_POSIBLE | {_E.VENDIDA, _E.CON_PROBLEMA, _E.REEMBOLSADA}


def ya_se_compro(estado: Estado) -> bool:
    return estado in _YA_COMPRADAS


def pide_confirmar_cobro(estado: Estado) -> bool:
    """De una que ya salió con reembolso no se pide confirmar el cobro (se puede, si quieres)."""
    return estado is not Estado.REEMBOLSADA


def puede_cambiar(actual: Estado, nuevo: Estado, antes_del_problema: Estado | None = None) -> bool:
    if actual is _E.CON_PROBLEMA and antes_del_problema in CON_PROBLEMA_POSIBLE:
        return nuevo in _CAMBIOS[actual] or nuevo is antes_del_problema
    return nuevo in _CAMBIOS[actual]


def exigir_cambio(actual: Estado, nuevo: Estado, antes_del_problema: Estado | None = None) -> None:
    if not puede_cambiar(actual, nuevo, antes_del_problema):
        raise CambioNoPermitidoError(
            f"Una chaqueta en «{nombre(actual)}» no puede pasar a «{nombre(nuevo)}»"
        )


def todavia_puede_comprarse(termino: datetime, ahora: datetime) -> bool:
    """Tras terminar un anuncio quedan 3 días para marcar «La compré»."""
    return a_utc(ahora) - a_utc(termino) <= timedelta(days=DIAS_PARA_COMPRAR_UN_TERMINADO)
