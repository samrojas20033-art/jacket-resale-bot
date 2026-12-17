"""Los problemas que puede tener una compra (sección 7)."""

from enum import StrEnum


class TipoProblema(StrEnum):
    CANCELADA = "cancelada"
    NO_LLEGO = "no_llego"
    NO_COMO_SE_DESCRIBIO = "no_como_se_describio"
    PERDIDA_O_DANO = "perdida_o_dano"


_NOMBRES = {
    TipoProblema.CANCELADA: "El vendedor la canceló",
    TipoProblema.NO_LLEGO: "No llegó",
    TipoProblema.NO_COMO_SE_DESCRIBIO: "No es como se describió",
    TipoProblema.PERDIDA_O_DANO: "Se perdió o se dañó conmigo o en el casillero",
}


def nombre_del_problema(tipo: TipoProblema) -> str:
    return _NOMBRES[tipo]


def sale_siempre(tipo: TipoProblema) -> bool:
    """Si no hay chaqueta con la que quedarse."""
    return tipo in (TipoProblema.CANCELADA, TipoProblema.NO_LLEGO)
