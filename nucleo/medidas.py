"""Las medidas de una chaqueta como se escriben en la ventana."""

import re
from decimal import Decimal

from nucleo.dinero import ValorInvalidoError

_NUMERO = re.compile(r"[0-9]{1,3}([.,][0-9])?")


def leer_centimetros(texto: str) -> Decimal:
    """«56», «56,5» o «56.5 cm»: la coma y el punto son decimales (máximo uno)."""
    limpio = texto.strip().lower().removesuffix("cm").strip()
    if not _NUMERO.fullmatch(limpio):
        raise ValorInvalidoError(f"No entiendo esta medida en centímetros: {texto!r}")
    return Decimal(limpio.replace(",", "."))
