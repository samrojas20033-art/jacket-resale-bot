"""Puntaje de precio/calidad de 0 a 100.

Cada parte vale hasta su peso y las alertas restan:
- margen: en proporción hasta el "margen completo" (con 120 %, un margen de 60 % vale la mitad);
- reputación del vendedor: la mitad en el mínimo exigido y todo con 100 %; sin dato o debajo, nada;
- condición: nueva con etiquetas todo; nueva sin etiquetas y usada, su porcentaje;
- fotos: en proporción hasta las "fotos completas";
- marca y modelo: la mitad si el anuncio declara la marca y la otra si el tipo se sabe con certeza
  (la Fase 9 lo cambiará por lo aprendido de las ventas).
Si los pesos no suman 100 se reescalan. El total queda entre 0 y 100, mitad hacia arriba.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from nucleo.dinero import ValorInvalidoError
from nucleo.filtros import CondicionAnuncio

_CERO = Decimal(0)
_UNO = Decimal(1)
_DOS = Decimal(2)
_CIEN = Decimal(100)


@dataclass(frozen=True, slots=True)
class ParametrosPuntaje:
    """Los pesos son puntos; el margen y las condiciones, fracciones (1.2 = 120 %)."""

    peso_margen: Decimal = Decimal(40)
    peso_reputacion: Decimal = Decimal(20)
    peso_condicion: Decimal = Decimal(15)
    peso_fotos: Decimal = Decimal(15)
    peso_marca_modelo: Decimal = Decimal(10)
    resta_falsificacion: Decimal = Decimal(40)
    resta_pocas_fotos: Decimal = Decimal(10)
    margen_completo: Decimal = Decimal("1.2")
    fotos_completas: int = 8
    minimo_fotos: int = 5
    valor_nueva_sin_etiquetas: Decimal = Decimal("0.85")
    valor_usada: Decimal = Decimal("0.70")

    def __post_init__(self) -> None:
        if self.suma_de_pesos <= 0:
            raise ValorInvalidoError("Algún peso del puntaje debe ser mayor que cero")
        if self.margen_completo <= 0:
            raise ValorInvalidoError("El margen completo debe ser mayor que cero")
        if self.fotos_completas < 1:
            raise ValorInvalidoError("Las fotos completas deben ser al menos 1")

    @property
    def suma_de_pesos(self) -> Decimal:
        return (
            self.peso_margen
            + self.peso_reputacion
            + self.peso_condicion
            + self.peso_fotos
            + self.peso_marca_modelo
        )


@dataclass(frozen=True, slots=True)
class SenalesAnuncio:
    """Lo que el anuncio dice de su calidad (además del margen)."""

    condicion: CondicionAnuncio
    fotos: int
    vendedor_positivas: Decimal | None
    reputacion_minima: Decimal  # la exigida para esa condición (98 = 98 %)
    marca_confirmada: bool
    tipo_confirmado: bool


@dataclass(frozen=True, slots=True)
class Puntaje:
    total: int
    partes: tuple[tuple[str, Decimal], ...]  # el desglose; las restas van en negativo


def pocas_fotos(fotos: int, parametros: ParametrosPuntaje) -> bool:
    """Con menos fotos de las debidas el anuncio se marca "revisar autenticidad"."""
    return fotos < parametros.minimo_fotos


def _entre_0_y_1(valor: Decimal) -> Decimal:
    return min(max(valor, _CERO), _UNO)


def _reputacion(positivas: Decimal | None, minima: Decimal) -> Decimal:
    if positivas is None or positivas < minima:
        return _CERO
    if minima >= _CIEN:
        return _UNO
    return _entre_0_y_1((_UNO + (positivas - minima) / (_CIEN - minima)) / _DOS)


def calcular_puntaje(
    margen: Decimal,
    senales: SenalesAnuncio,
    posible_falsificacion: bool,
    parametros: ParametrosPuntaje,
) -> Puntaje:
    """`margen` como fracción (0,6 = 60 %)."""
    p = parametros
    condicion = {
        "nueva_con_etiquetas": _UNO,
        "nueva_sin_etiquetas": p.valor_nueva_sin_etiquetas,
        "usada": p.valor_usada,
    }[senales.condicion]
    certeza = Decimal(int(senales.marca_confirmada) + int(senales.tipo_confirmado)) / _DOS
    ganadas = (
        ("margen", p.peso_margen * _entre_0_y_1(margen / p.margen_completo)),
        (
            "reputación del vendedor",
            p.peso_reputacion * _reputacion(senales.vendedor_positivas, senales.reputacion_minima),
        ),
        ("condición", p.peso_condicion * condicion),
        ("fotos", p.peso_fotos * _entre_0_y_1(Decimal(senales.fotos) / p.fotos_completas)),
        ("marca y modelo", p.peso_marca_modelo * certeza),
    )
    # Multiplicar antes de dividir mantiene exactos los puntos cuando los pesos suman 100.
    partes = [(nombre, puntos * _CIEN / p.suma_de_pesos) for nombre, puntos in ganadas]
    if posible_falsificacion:
        partes.append(("posible falsificación", -p.resta_falsificacion))
    if pocas_fotos(senales.fotos, p):
        partes.append(("menos fotos de las debidas", -p.resta_pocas_fotos))
    suma = sum((puntos for _, puntos in partes), _CERO)
    total = int(min(max(suma, _CERO), _CIEN).quantize(_UNO, rounding=ROUND_HALF_UP))
    return Puntaje(total, tuple(partes))
