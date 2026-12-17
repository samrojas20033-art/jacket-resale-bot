"""Partir un mensaje largo en varios, para el límite de Telegram.

Se corta en el último renglón en blanco que quepa; si no hay, en el último salto de línea; si
no, en el último espacio, y así un link no queda partido. Solo una "palabra" más larga que el
límite se corta por la mitad.

El largo se cuenta en unidades UTF-16 (un emoji vale 2): nunca da menos que el número de
caracteres, así que ninguna parte se pasa del límite.
"""

LIMITE_TELEGRAM = 4096
_SEPARADORES = ("\n\n", "\n", " ")


def largo(texto: str) -> int:
    """Cuánto ocupa un texto, en unidades UTF-16."""
    return sum(2 if ord(c) > 0xFFFF else 1 for c in texto)


def _caben(texto: str, limite: int) -> int:
    """Cuántos caracteres del principio de `texto` caben en `limite`."""
    usado = 0
    for posicion, caracter in enumerate(texto):
        usado += largo(caracter)
        if usado > limite:
            return posicion
    return len(texto)


def _corte(texto: str, tope: int) -> int:
    for separador in _SEPARADORES:
        posicion = texto.rfind(separador, 0, tope + len(separador))
        if posicion > 0:
            return posicion
    return tope


def dividir(texto: str, limite: int = LIMITE_TELEGRAM) -> list[str]:
    """Las partes de `texto`, en orden y sin partes vacías. Un texto en blanco da `[]`."""
    if limite < 2:
        raise ValueError("el límite debe dejar caber al menos un carácter")
    partes: list[str] = []
    resto = texto.strip()
    while resto:
        tope = _caben(resto, limite)
        if tope < len(resto):
            tope = _corte(resto, tope)
        partes.append(resto[:tope].rstrip())
        resto = resto[tope:].lstrip()
    return partes
