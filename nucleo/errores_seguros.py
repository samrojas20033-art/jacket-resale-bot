"""Describir un error sin copiar su mensaje: tipo y lugares donde pasó, para los logs.

El mensaje de una librería (y el de sus causas) puede traer direcciones, tokens o datos privados.
"""

import traceback
from pathlib import PurePath

_ULTIMOS = 6


def describir_sin_mensaje(error: BaseException) -> str:
    """Por ejemplo: `RuntimeError en cola.py:80 (_uno) > red.py:41 (obtener)`."""
    pasos = [
        f"{PurePath(f.filename).name}:{f.lineno} ({f.name})"
        for f in traceback.extract_tb(error.__traceback__)[-_ULTIMOS:]
    ]
    lugar = f" en {' > '.join(pasos)}" if pasos else ""
    return f"{type(error).__name__}{lugar}"
