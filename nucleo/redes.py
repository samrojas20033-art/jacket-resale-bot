"""Publicaciones de Facebook e Instagram (sección 7): estados y cambios permitidos.

Cada red va por separado. «Corregir» no es un cambio de esta tabla: anula el último cambio y la
publicación vuelve al estado anterior. Lo único que reabre una publicación cerrada es que la
venta se devuelva.
"""

from enum import StrEnum

from nucleo.dinero import ValorInvalidoError
from nucleo.estados import Estado


class CambioNoPermitidoError(ValorInvalidoError):
    """La publicación no puede pasar de un estado al otro."""


class Red(StrEnum):
    FACEBOOK = "facebook"
    INSTAGRAM = "instagram"


class EstadoRed(StrEnum):
    BORRADOR = "borrador"
    LISTO = "listo"
    PUBLICADO = "publicado"
    ACTUALIZADO = "actualizado"
    CERRADO = "cerrado"


_R = Red
_S = EstadoRed

REDES = (_R.FACEBOOK, _R.INSTAGRAM)

_NOMBRES_RED = {_R.FACEBOOK: "Facebook", _R.INSTAGRAM: "Instagram"}

_NOMBRES = {
    _S.BORRADOR: "Borrador",
    _S.LISTO: "Listo para publicar",
    _S.PUBLICADO: "Publicado",
    _S.ACTUALIZADO: "Actualizado",
    _S.CERRADO: "Cerrado",
}

_CAMBIOS: dict[EstadoRed, frozenset[EstadoRed]] = {
    _S.BORRADOR: frozenset({_S.LISTO, _S.CERRADO}),
    _S.LISTO: frozenset({_S.PUBLICADO, _S.CERRADO}),
    _S.PUBLICADO: frozenset({_S.ACTUALIZADO, _S.CERRADO}),
    _S.ACTUALIZADO: frozenset({_S.ACTUALIZADO, _S.CERRADO}),
    _S.CERRADO: frozenset(),
}

_PROXIMOS = {
    _S.BORRADOR: "Esperar a que llegue a Bogotá",
    _S.LISTO: "Publicarla y marcar «Publicado»",
    _S.PUBLICADO: "Venderla (y actualizar el precio cuando haya rebaja)",
    _S.ACTUALIZADO: "Venderla (y actualizar el precio cuando haya rebaja)",
}

# Una publicación se puede publicar y actualizar solo después de «Llegó a Bogotá».
ABIERTOS = frozenset({_S.BORRADOR, _S.LISTO, _S.PUBLICADO, _S.ACTUALIZADO})
YA_PUBLICADOS = frozenset({_S.PUBLICADO, _S.ACTUALIZADO})


def nombre(estado: EstadoRed) -> str:
    return _NOMBRES[estado]


def nombre_de_la_red(red: Red) -> str:
    return _NOMBRES_RED[red]


def proximo_paso(estado: EstadoRed) -> str:
    return _PROXIMOS.get(estado, "")


def puede_cambiar(actual: EstadoRed, nuevo: EstadoRed) -> bool:
    return nuevo in _CAMBIOS[actual]


def exigir_cambio(actual: EstadoRed, nuevo: EstadoRed) -> None:
    if not puede_cambiar(actual, nuevo):
        raise CambioNoPermitidoError(
            f"Una publicación en «{nombre(actual)}» no puede pasar a «{nombre(nuevo)}»"
        )


def puede_reabrirse(actual: EstadoRed) -> bool:
    """Solo una cerrada, y solo cuando la venta se devuelve (lo decide quien la reabre)."""
    return actual is _S.CERRADO


# --- Qué le toca a una publicación según dónde va su chaqueta ---

_C = Estado
# Desde que se compra hasta que se vende, la chaqueta tiene sus dos publicaciones.
CON_PUBLICACIONES = frozenset(
    {_C.EN_CAMINO_CASILLERO, _C.EN_CASILLERO, _C.DESPACHADA, _C.EN_INVENTARIO, _C.PUBLICADA}
)
# Puede publicarse desde que llegó a Bogotá.
EN_BOGOTA = frozenset({_C.EN_INVENTARIO, _C.PUBLICADA})


class Accion(StrEnum):
    NADA = "nada"
    CERRAR = "cerrar"  # se vendió, salió por un problema o se deshizo la compra
    REABRIR = "reabrir"  # la venta se devolvió o se corrigió: vuelve a «Listo para publicar»
    CORREGIR_ULTIMO = "corregir_ultimo"  # deshacer el último cambio: volvió a no estar en Bogotá


def accion_para(publicacion: EstadoRed, chaqueta: Estado | None) -> Accion:
    """`chaqueta` vacía: la compra ya no está en pie. Con un problema abierto no se cambia nada
    (la chaqueta vuelve a su estado anterior o sale)."""
    if chaqueta is _C.CON_PROBLEMA:
        return Accion.NADA
    if chaqueta not in CON_PUBLICACIONES:
        return Accion.NADA if publicacion is _S.CERRADO else Accion.CERRAR
    llego = chaqueta in EN_BOGOTA
    if publicacion is _S.CERRADO:
        return Accion.REABRIR if llego else Accion.CORREGIR_ULTIMO
    if publicacion is _S.LISTO and not llego:
        return Accion.CORREGIR_ULTIMO
    return Accion.NADA
