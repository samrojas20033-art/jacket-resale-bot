"""Ritmo tranquilo para una cuenta nueva de Instagram (Fase 5). Una cuenta nueva que publica mucho
de golpe puede parecer spam y perder alcance o quedar restringida. Puro: solo cuenta y avisa.
"""

MAXIMO_PUBLICACIONES_POR_DIA = 2
MAXIMO_HISTORIAS_POR_DIA = 5  # «unas pocas»

RECOMENDACION = (
    "Como la cuenta es nueva, ve con calma las primeras semanas: como máximo 1 o 2 publicaciones "
    "y unas pocas historias al día, en horarios distintos. Publicar mucho de golpe puede parecer "
    "spam y hacer perder alcance o que Instagram restrinja la cuenta."
)


def aviso(publicaciones_del_dia: int, historias_del_dia: int = 0) -> str | None:
    """El aviso si el día ya pasa del ritmo tranquilo; nada si va bien."""
    partes: list[str] = []
    if publicaciones_del_dia > MAXIMO_PUBLICACIONES_POR_DIA:
        partes.append(
            f"{publicaciones_del_dia} publicaciones en un día (lo tranquilo es "
            f"{MAXIMO_PUBLICACIONES_POR_DIA} como máximo)"
        )
    if historias_del_dia > MAXIMO_HISTORIAS_POR_DIA:
        partes.append(
            f"{historias_del_dia} historias en un día (lo tranquilo es "
            f"{MAXIMO_HISTORIAS_POR_DIA} como máximo)"
        )
    if not partes:
        return None
    return "Ritmo alto para una cuenta nueva: " + " y ".join(partes) + ". Reparte lo que falta."
