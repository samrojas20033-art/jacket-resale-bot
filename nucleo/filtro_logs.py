"""Tapa llaves, tokens y datos de clientes en cualquier texto antes de que llegue a un log.

Cubre lo que el programa conoce (los valores reales de las llaves de `.env`) y lo que tiene una
forma reconocible (la dirección de la API de Telegram lleva el token; los encabezados
`Authorization`; `clave=valor` en direcciones y errores de las librerías HTTP; correos y
celulares). Es una red de seguridad: lo correcto sigue siendo no escribir secretos en los logs.
"""

import re
from collections.abc import Iterable

TAPADO = "[TAPADO]"
_LARGO_MINIMO_SECRETO = 6  # un "secreto" de 1 o 2 letras taparía medio log

_NOMBRES_SECRETOS = (
    r"token|access_token|refresh_token|api[_-]?key|apikey|secret|client_secret|password|"
    r"passwd|contrase(?:ñ|n)a|clave|authorization|key"
)

_PATRONES: tuple[tuple[re.Pattern[str], str], ...] = (
    # https://api.telegram.org/bot123456:ABC-def/sendMessage
    (re.compile(r"(?i)\bbot\d{5,}:[\w-]{10,}"), f"bot{TAPADO}"),
    # Authorization: Bearer xxx  /  Bearer xxx
    (re.compile(r"(?i)\b(bearer|basic)\s+[\w.~+/=-]{6,}"), rf"\1 {TAPADO}"),
    # clave=valor, "clave": "valor", clave: valor
    (
        re.compile(
            rf"""(?ix)
            (?P<nombre>["']?(?:{_NOMBRES_SECRETOS})["']?\s*[=:]\s*)
            (?P<comilla>["']?)
            (?P<valor>[^\s"'&,;)}}\]]+)
            """
        ),
        rf"\g<nombre>\g<comilla>{TAPADO}",
    ),
    # Correos
    (re.compile(r"(?i)\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), TAPADO),
    # Celulares de Colombia: 300 123 4567, 3001234567, +57 300 123 4567
    (re.compile(r"(?<![\d.])(?:\+?57[\s-]?)?3\d{2}[\s-]?\d{3}[\s-]?\d{4}(?!\d)"), TAPADO),
)


class Ocultador:
    """Tapa los secretos conocidos y los que tienen forma reconocible."""

    def __init__(self, secretos: Iterable[str] = ()) -> None:
        validos = {s.strip() for s in secretos if len(s.strip()) >= _LARGO_MINIMO_SECRETO}
        # Los más largos primero: si un secreto contiene a otro, se tapa completo.
        self._secretos = tuple(sorted(validos, key=len, reverse=True))

    def limpiar(self, texto: str) -> str:
        for secreto in self._secretos:
            texto = texto.replace(secreto, TAPADO)
        for patron, reemplazo in _PATRONES:
            texto = patron.sub(reemplazo, texto)
        return texto
