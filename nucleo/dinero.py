"""Tipos de dinero exactos, redondeos y repartos.

- `Pesos`: enteros (pesos colombianos).
- `CentavosUSD`: enteros (dólares en centavos).
- `TRM`: `Decimal` exacto, siempre mayor que cero.

Tres tipos distintos para que pyright no deje mezclarlos. Nunca se usa `float` ni el
`round()` de Python (redondea al par): todo redondeo es `ROUND_HALF_UP`.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal, Self

_UNO = Decimal(1)
_CIEN = Decimal(100)

Sentido = Literal["arriba", "abajo", "cercano"]


class ValorInvalidoError(ValueError):
    """Un monto, una TRM o un reparto no tiene sentido."""


def _exigir_entero(valor: object, nombre: str) -> int:
    # bool es subclase de int: `True` no es dinero.
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise TypeError(f"{nombre} debe ser un entero, no {type(valor).__name__}")
    return valor


@dataclass(frozen=True, slots=True, order=True)
class Pesos:
    """Pesos colombianos enteros."""

    valor: int

    def __post_init__(self) -> None:
        _exigir_entero(self.valor, "Pesos")

    def __add__(self, otro: Self) -> Self:
        if not isinstance(otro, Pesos):  # pyright: ignore[reportUnnecessaryIsInstance]
            return NotImplemented
        return type(self)(self.valor + otro.valor)

    def __sub__(self, otro: Self) -> Self:
        if not isinstance(otro, Pesos):  # pyright: ignore[reportUnnecessaryIsInstance]
            return NotImplemented
        return type(self)(self.valor - otro.valor)

    def __neg__(self) -> Self:
        return type(self)(-self.valor)


@dataclass(frozen=True, slots=True, order=True)
class CentavosUSD:
    """Dólares como enteros en centavos."""

    valor: int

    def __post_init__(self) -> None:
        _exigir_entero(self.valor, "CentavosUSD")

    def __add__(self, otro: Self) -> Self:
        if not isinstance(otro, CentavosUSD):  # pyright: ignore[reportUnnecessaryIsInstance]
            return NotImplemented
        return type(self)(self.valor + otro.valor)

    def __sub__(self, otro: Self) -> Self:
        if not isinstance(otro, CentavosUSD):  # pyright: ignore[reportUnnecessaryIsInstance]
            return NotImplemented
        return type(self)(self.valor - otro.valor)

    def __neg__(self) -> Self:
        return type(self)(-self.valor)


@dataclass(frozen=True, slots=True, order=True)
class TRM:
    """Pesos por dólar, exacta y positiva."""

    valor: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.valor, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError(f"TRM debe ser Decimal, no {type(self.valor).__name__}")
        if not self.valor.is_finite() or self.valor <= 0:
            raise ValorInvalidoError("La TRM debe ser mayor que cero")

    @classmethod
    def desde_texto(cls, texto: str) -> Self:
        """Lee '3.300', '3.300,50' o '3300.50'."""
        return cls(_decimal_desde_texto(texto))


def redondear_peso(valor: Decimal) -> int:
    """Redondea al peso entero, la mitad hacia arriba (lejos de cero)."""
    return int(valor.quantize(_UNO, rounding=ROUND_HALF_UP))


def a_pesos(usd: CentavosUSD, trm: TRM, recargo: Decimal = Decimal(0)) -> Pesos:
    """Convierte dólares a pesos: `usd * TRM * (1 + recargo)`, redondeado al peso."""
    if not isinstance(recargo, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError("El recargo debe ser Decimal")
    bruto = Decimal(usd.valor) / _CIEN * trm.valor * (_UNO + recargo)
    return Pesos(redondear_peso(bruto))


def redondear_a_multiplo(monto: Pesos, multiplo: int, sentido: Sentido) -> Pesos:
    """Redondea a un múltiplo (por ejemplo, $10.000) hacia arriba, abajo o al más cercano."""
    _exigir_entero(multiplo, "El múltiplo")
    if multiplo <= 0:
        raise ValorInvalidoError("El múltiplo debe ser mayor que cero")
    modo = {"arriba": ROUND_CEILING, "abajo": ROUND_FLOOR, "cercano": ROUND_HALF_UP}[sentido]
    cociente = (Decimal(monto.valor) / multiplo).quantize(_UNO, rounding=modo)
    return Pesos(int(cociente) * multiplo)


def repartir(total: int, pesos: Sequence[int | Decimal]) -> list[int]:
    """Reparte `total` en partes proporcionales a `pesos`, con suma exacta.

    Cada parte se redondea hacia abajo y los pesos que sobran van a las partes con mayor
    fracción; si hay empate, a la primera de la lista (así el resultado es siempre el mismo).
    """
    _exigir_entero(total, "El total")
    if not pesos:
        raise ValorInvalidoError("No hay partes entre las que repartir")
    base = [_a_decimal(p) for p in pesos]
    if any(p < 0 for p in base):
        raise ValorInvalidoError("Los pesos del reparto no pueden ser negativos")
    suma = sum(base, Decimal(0))
    if suma == 0:
        raise ValorInvalidoError("La suma de los pesos del reparto debe ser mayor que cero")

    exactas = [Decimal(total) * p / suma for p in base]
    partes = [int(e.to_integral_value(rounding=ROUND_FLOOR)) for e in exactas]
    sobran = total - sum(partes)
    por_fraccion = sorted(range(len(base)), key=lambda i: (-(exactas[i] - partes[i]), i))
    for i in por_fraccion[:sobran]:
        partes[i] += 1
    return partes


def _a_decimal(valor: int | Decimal) -> Decimal:
    if isinstance(valor, bool) or not isinstance(valor, int | Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError("Los pesos del reparto deben ser enteros o Decimal")
    return Decimal(valor)


_SOLO_PESOS = re.compile(r"\d{1,3}(?:\.\d{3})+|\d+")
_SOLO_DOLARES = re.compile(r"\d+(?:[.,]\d+)?")
_DOLARES_MILES_PUNTO = re.compile(r"\d{1,3}(?:\.\d{3})+,\d+")  # 1.234,50
_DOLARES_MILES_COMA = re.compile(r"\d{1,3}(?:,\d{3})+\.\d+")  # 1,234.50


def _limpiar(texto: str, simbolos: tuple[str, ...]) -> str:
    limpio = texto.strip()
    for simbolo in simbolos:
        limpio = limpio.removeprefix(simbolo).strip()
    return limpio


def leer_pesos(texto: str) -> Pesos:
    """Lee '$1.200.000', '1.200.000' o '1200000'. El punto es de miles, nunca decimal."""
    limpio = _limpiar(texto, ("$", "COP"))
    if not _SOLO_PESOS.fullmatch(limpio) or not limpio.isascii():
        raise ValorInvalidoError(f"No entiendo este monto en pesos: {texto!r}")
    return Pesos(int(limpio.replace(".", "")))


def leer_dolares(texto: str) -> CentavosUSD:
    """Lee '87,74', '87.74', 'USD 87', '$1,234.50' o '1.234,50' y devuelve centavos."""
    limpio = _limpiar(texto, ("USD", "US$", "$")).replace(" ", "")
    if "," in limpio and "." in limpio:
        # Con los dos signos, el decimal es el que aparece al final:
        # «1,234.50» (miles con coma) o «1.234,50» (miles con punto, como en Colombia).
        # Los miles deben venir bien agrupados (de a tres cifras); si no, se rechaza.
        if _DOLARES_MILES_PUNTO.fullmatch(limpio):
            limpio = limpio.replace(".", "")
        elif _DOLARES_MILES_COMA.fullmatch(limpio):
            limpio = limpio.replace(",", "")
    if not _SOLO_DOLARES.fullmatch(limpio) or not limpio.isascii():
        raise ValorInvalidoError(f"No entiendo este monto en dólares: {texto!r}")
    dolares = Decimal(limpio.replace(",", "."))
    return CentavosUSD(int((dolares * _CIEN).quantize(_UNO, rounding=ROUND_HALF_UP)))


def _decimal_desde_texto(texto: str) -> Decimal:
    """'3.300,50' → 3300.50; '3300.50' → 3300.50; '3.300' → 3300."""
    limpio = texto.strip().replace(" ", "")
    if "," in limpio:
        limpio = limpio.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", limpio):
        limpio = limpio.replace(".", "")
    try:
        return Decimal(limpio)
    except InvalidOperation as error:
        raise ValorInvalidoError(f"No entiendo este número: {texto!r}") from error
