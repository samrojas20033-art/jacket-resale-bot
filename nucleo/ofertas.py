"""Evaluación de anuncios, escalera de ofertas y recomendación ante contraofertas.

Un precio "cabe" si no pasa del precio máximo exacto (el que deja el margen mínimo y respeta el
tope de costo máximo). Las ofertas y pujas bajan siempre al dólar entero, para no pasarse.
"""

from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, Decimal
from typing import Literal

from nucleo.costos import (
    CostoCompra,
    ParametrosCosto,
    calcular_costo,
    margen,
    precio_maximo_exacto,
    puja_maxima,
    supera_tope,
)
from nucleo.dinero import CentavosUSD, Pesos, ValorInvalidoError

_UNO = Decimal(1)
_CIEN = Decimal(100)

TipoAnuncio = Literal["comprar_ahora", "subasta", "mejor_oferta"]
ResultadoEvaluacion = Literal["califica", "solo_con_oferta", "excluida"]
AccionContraoferta = Literal["aceptar", "contraofertar", "descartar"]


@dataclass(frozen=True, slots=True)
class ParametrosOferta:
    """Oferta inicial (fracción del precio de lista), subida por escalón e intentos."""

    inicial: Decimal = Decimal("0.60")
    subida: Decimal = Decimal("0.10")
    intentos: int = 3

    def __post_init__(self) -> None:
        for nombre, valor in (("La oferta inicial", self.inicial), ("La subida", self.subida)):
            if not isinstance(valor, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
                raise TypeError(f"{nombre} debe ser Decimal, no {type(valor).__name__}")
        if not Decimal(0) < self.inicial <= _UNO:
            raise ValorInvalidoError("La oferta inicial debe estar entre 0 % (sin incluir) y 100 %")
        if self.subida < 0:
            raise ValorInvalidoError("La subida por escalón no puede ser negativa")
        _exigir_intentos(self.intentos)


def _exigir_intentos(intentos: object) -> int:
    if isinstance(intentos, bool) or not isinstance(intentos, int):
        raise TypeError("Los intentos deben ser un número entero")
    if intentos < 0:
        raise ValorInvalidoError("Los intentos no pueden ser negativos")
    return intentos


@dataclass(frozen=True, slots=True)
class Evaluacion:
    """Resultado de evaluar un anuncio.

    `costo` es el del `precio_evaluado` (el de lista, o la oferta inicial en "solo con oferta");
    `margen_lista` es el margen que dejaría comprar al precio de lista.
    """

    resultado: ResultadoEvaluacion
    precio_evaluado: CentavosUSD
    costo: CostoCompra
    margen_lista: Decimal
    supera_tope: bool


@dataclass(frozen=True, slots=True)
class Escalera:
    """Ofertas sugeridas, de menor a mayor; `comprar_a_lista`: llegó al precio de lista.
    `margenes`: el que deja cada escalón."""

    escalones: tuple[CentavosUSD, ...]
    comprar_a_lista: bool
    margenes: tuple[Decimal, ...] = field(default=(), compare=False)  # salen de los escalones


@dataclass(frozen=True, slots=True)
class Recomendacion:
    """Qué hacer con una contraoferta. `monto` es el de aceptar o el de la nueva contraoferta."""

    accion: AccionContraoferta
    monto: CentavosUSD | None
    margen: Decimal


def _cabe(
    precio: CentavosUSD,
    envio: CentavosUSD,
    libras: Decimal,
    venta: Pesos,
    parametros: ParametrosCosto,
) -> bool:
    maximo = precio_maximo_exacto(venta, envio, libras, parametros)
    return Decimal(precio.valor) / _CIEN <= maximo


def _bajar_al_dolar(precio_lista: CentavosUSD, fraccion: Decimal) -> CentavosUSD:
    dolares = Decimal(precio_lista.valor) * fraccion / _CIEN
    return CentavosUSD(int(dolares.to_integral_value(rounding=ROUND_FLOOR)) * 100)


def evaluar_anuncio(
    precio_lista: CentavosUSD,
    envio: CentavosUSD,
    libras: Decimal,
    venta: Pesos,
    tipo: TipoAnuncio,
    parametros: ParametrosCosto,
    oferta: ParametrosOferta,
) -> Evaluacion:
    """Comprar ahora y subasta se evalúan con su precio actual; Mejor oferta, con la oferta inicial
    cuando el precio de lista no alcanza el margen ("solo con oferta")."""
    costo_lista = calcular_costo(precio_lista, envio, libras, parametros)
    margen_lista = margen(venta, costo_lista)

    if _cabe(precio_lista, envio, libras, venta, parametros):
        return Evaluacion(
            "califica",
            precio_lista,
            costo_lista,
            margen_lista,
            supera_tope(costo_lista.costo_exacto, parametros),
        )
    if tipo != "mejor_oferta":
        return Evaluacion(
            "excluida",
            precio_lista,
            costo_lista,
            margen_lista,
            supera_tope(costo_lista.costo_exacto, parametros),
        )

    inicial = _bajar_al_dolar(precio_lista, oferta.inicial)
    costo_oferta = calcular_costo(inicial, envio, libras, parametros)
    cabe = inicial.valor > 0 and _cabe(inicial, envio, libras, venta, parametros)
    return Evaluacion(
        "solo_con_oferta" if cabe else "excluida",
        inicial,
        costo_oferta,
        margen_lista,
        supera_tope(costo_oferta.costo_exacto, parametros),
    )


def escalera_ofertas(
    precio_lista: CentavosUSD,
    envio: CentavosUSD,
    libras: Decimal,
    venta: Pesos,
    parametros: ParametrosCosto,
    oferta: ParametrosOferta,
    intentos_disponibles: int | None = None,
) -> Escalera:
    """Escalera de ofertas: oferta inicial y cada escalón sube lo configurado.

    - Un escalón sobre el precio máximo se reemplaza por el máximo y la escalera termina.
    - Un escalón que llega al precio de lista o lo pasa la termina; si la lista cabe, la
      sugerencia es comprar a lista.
    - Nunca hay más escalones que los intentos disponibles ni escalones repetidos.
    """
    disponibles = oferta.intentos if intentos_disponibles is None else intentos_disponibles
    _exigir_intentos(disponibles)
    maxima = puja_maxima(venta, envio, libras, parametros)
    lista_cabe = _cabe(precio_lista, envio, libras, venta, parametros)

    escalones: list[CentavosUSD] = []
    comprar_a_lista = False
    for numero in range(disponibles):
        paso = _bajar_al_dolar(precio_lista, oferta.inicial + oferta.subida * numero)
        if paso.valor >= precio_lista.valor and lista_cabe:
            comprar_a_lista = True
            break
        if paso.valor > maxima.valor:
            paso = maxima
            termina = True
        else:
            termina = False
        if paso.valor > 0 and (not escalones or paso.valor > escalones[-1].valor):
            escalones.append(paso)
        if termina:
            break
    margenes = tuple(
        margen(venta, calcular_costo(paso, envio, libras, parametros)) for paso in escalones
    )
    return Escalera(tuple(escalones), comprar_a_lista, margenes)


def recomendar_contraoferta(
    contraoferta: CentavosUSD,
    envio: CentavosUSD,
    libras: Decimal,
    venta: Pesos,
    parametros: ParametrosCosto,
    *,
    intentos_restantes: int,
    ya_ofrecio_maximo: bool,
) -> Recomendacion:
    """Acepta si deja el margen mínimo; si no, contraoferta con el máximo (si quedan intentos y
    no se había ofrecido ya); si no, descarta."""
    _exigir_intentos(intentos_restantes)
    margen_contraoferta = margen(venta, calcular_costo(contraoferta, envio, libras, parametros))
    if _cabe(contraoferta, envio, libras, venta, parametros):
        return Recomendacion("aceptar", contraoferta, margen_contraoferta)
    if intentos_restantes > 0 and not ya_ofrecio_maximo:
        maxima = puja_maxima(venta, envio, libras, parametros)
        if maxima.valor > 0:
            return Recomendacion("contraofertar", maxima, margen_contraoferta)
    return Recomendacion("descartar", None, margen_contraoferta)
