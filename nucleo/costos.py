"""Costos de una chaqueta, precio máximo, tope de búsqueda y tope de costo máximo.

Las decisiones (¿cabe en el margen?, ¿pasa el tope?) se toman con el costo exacto, sin
redondear; los montos que se muestran se redondean (centavos y pesos). Así un precio que se
muestra como permitido nunca deja un margen menor que el mínimo.

Costo máximo por chaqueta (puesta en Bogotá, con envío, impuestos y casillero):
    max(min(venta ÷ (1 + margen mínimo), tope), venta ÷ (1 + margen para superar el tope))
Lo que pasa del tope pero deja el margen alto se muestra aparte ("Supera tu tope").
"""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from nucleo.dinero import TRM, CentavosUSD, Pesos, ValorInvalidoError, redondear_peso

_UNO = Decimal(1)
_CIEN = Decimal(100)


def _exigir_decimal(valor: object, nombre: str) -> Decimal:
    if not isinstance(valor, Decimal):
        raise TypeError(f"{nombre} debe ser Decimal, no {type(valor).__name__}")
    if not valor.is_finite() or valor < 0:
        raise ValorInvalidoError(f"{nombre} no puede ser negativo")
    return valor


@dataclass(frozen=True, slots=True)
class ParametrosCosto:
    """Parámetros de compra que salen de la configuración (las pruebas pasan los suyos)."""

    trm: TRM
    recargo_tarjeta: Decimal
    sales_tax: Decimal
    margen_minimo: Decimal
    otros_costos: Pesos = Pesos(0)  # noqa: RUF009 - Pesos es inmutable
    casillero_primera_libra: CentavosUSD = CentavosUSD(600)  # noqa: RUF009
    casillero_libra_adicional: CentavosUSD = CentavosUSD(300)  # noqa: RUF009
    costo_maximo: Pesos | None = None
    margen_para_superar_tope: Decimal = Decimal("0.80")

    def __post_init__(self) -> None:
        _exigir_decimal(self.recargo_tarjeta, "El recargo de la tarjeta")
        _exigir_decimal(self.sales_tax, "El sales tax")
        _exigir_decimal(self.margen_minimo, "El margen mínimo")
        _exigir_decimal(self.margen_para_superar_tope, "El margen para superar el tope")
        if self.costo_maximo is not None:
            if not isinstance(self.costo_maximo, Pesos):  # pyright: ignore[reportUnnecessaryIsInstance]
                raise TypeError("El costo máximo debe ser Pesos")
            if self.costo_maximo.valor <= 0:
                raise ValorInvalidoError("El costo máximo debe ser mayor que cero")
            if self.margen_para_superar_tope < self.margen_minimo:
                raise ValorInvalidoError(
                    "El margen para superar el tope no puede ser menor que el margen mínimo"
                )

    @property
    def factor_tarjeta(self) -> Decimal:
        """Pesos por dólar con el recargo de la tarjeta: `TRM * (1 + recargo)`."""
        return self.trm.valor * (_UNO + self.recargo_tarjeta)


@dataclass(frozen=True, slots=True)
class CostoCompra:
    """Desglose del costo de una chaqueta. `costo_exacto` (pesos sin redondear) decide."""

    precio: CentavosUSD
    envio: CentavosUSD
    sales_tax: CentavosUSD
    casillero: CentavosUSD
    costo_usd: CentavosUSD
    costo_cop: Pesos
    costo_exacto: Decimal


@dataclass(frozen=True, slots=True)
class TopesBusqueda:
    """Precio más alto que vale la pena buscar, según el tipo de anuncio."""

    comprar_ahora_y_subasta: CentavosUSD
    mejor_oferta: CentavosUSD


def _dolares(monto: CentavosUSD) -> Decimal:
    return Decimal(monto.valor) / _CIEN


def _centavos(valor: Decimal) -> CentavosUSD:
    """Redondea a centavos (mitad hacia arriba) un valor en centavos con decimales."""
    return CentavosUSD(redondear_peso(valor))


def casillero_usd(libras: Decimal, parametros: ParametrosCosto) -> CentavosUSD:
    """Primera libra + cada libra adicional; el peso se redondea hacia arriba, mínimo 1 libra."""
    if not isinstance(libras, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError("Las libras deben ser Decimal")
    if libras < 0:
        raise ValorInvalidoError("El peso no puede ser negativo")
    cobradas = max(1, int(libras.to_integral_value(rounding=ROUND_CEILING)))
    adicionales = cobradas - 1
    return CentavosUSD(
        parametros.casillero_primera_libra.valor
        + parametros.casillero_libra_adicional.valor * adicionales
    )


def calcular_costo(
    precio: CentavosUSD, envio: CentavosUSD, libras: Decimal, parametros: ParametrosCosto
) -> CostoCompra:
    """`costo_cop = (precio + envío + sales tax + casillero) × TRM × (1 + recargo) + otros`."""
    casillero = casillero_usd(libras, parametros)
    base_centavos = Decimal(precio.valor + envio.valor)
    sales_tax_exacto = base_centavos * parametros.sales_tax
    sales_tax = _centavos(sales_tax_exacto)
    total_centavos = base_centavos + sales_tax_exacto + Decimal(casillero.valor)
    costo_exacto = total_centavos / _CIEN * parametros.factor_tarjeta + Decimal(
        parametros.otros_costos.valor
    )
    return CostoCompra(
        precio=precio,
        envio=envio,
        sales_tax=sales_tax,
        casillero=casillero,
        costo_usd=CentavosUSD(precio.valor + envio.valor + sales_tax.valor + casillero.valor),
        costo_cop=Pesos(redondear_peso(costo_exacto)),
        costo_exacto=costo_exacto,
    )


def ganancia(venta: Pesos, costo: CostoCompra) -> Pesos:
    """`ganancia = precio de venta − costo`."""
    return venta - costo.costo_cop


def margen(venta: Pesos, costo: CostoCompra) -> Decimal:
    """`margen = ganancia ÷ costo` (fracción: 0,964 es 96,4 %)."""
    if costo.costo_cop.valor <= 0:
        raise ValorInvalidoError("El costo debe ser mayor que cero para calcular el margen")
    return Decimal(ganancia(venta, costo).valor) / Decimal(costo.costo_cop.valor)


def costo_maximo_exacto(venta: Pesos, parametros: ParametrosCosto) -> Decimal:
    """El costo más alto (en pesos, sin redondear) que se acepta para esa venta esperada."""
    base = Decimal(venta.valor) / (_UNO + parametros.margen_minimo)
    if parametros.costo_maximo is None:
        return base
    con_margen_alto = Decimal(venta.valor) / (_UNO + parametros.margen_para_superar_tope)
    return max(min(base, Decimal(parametros.costo_maximo.valor)), con_margen_alto)


def supera_tope(costo_exacto: Decimal, parametros: ParametrosCosto) -> bool:
    """¿El costo pasa de $500.000 (o el tope configurado)? Un costo igual al tope no lo supera."""
    return parametros.costo_maximo is not None and costo_exacto > Decimal(
        parametros.costo_maximo.valor
    )


def precio_maximo_exacto(
    venta: Pesos, envio: CentavosUSD, libras: Decimal, parametros: ParametrosCosto
) -> Decimal:
    """Precio máximo del artículo en dólares, sin redondear (puede salir negativo).

    `((costo_máximo − otros) ÷ (TRM × (1 + recargo)) − casillero) ÷ (1 + sales tax) − envío`.
    """
    sin_otros = costo_maximo_exacto(venta, parametros) - Decimal(parametros.otros_costos.valor)
    casillero = _dolares(casillero_usd(libras, parametros))
    return (sin_otros / parametros.factor_tarjeta - casillero) / (
        _UNO + parametros.sales_tax
    ) - _dolares(envio)


def precio_maximo(
    venta: Pesos, envio: CentavosUSD, libras: Decimal, parametros: ParametrosCosto
) -> CentavosUSD:
    """El precio máximo para mostrar, en centavos (informativo: las decisiones usan el exacto)."""
    exacto = precio_maximo_exacto(venta, envio, libras, parametros)
    return CentavosUSD(max(0, redondear_peso(exacto * _CIEN)))


def puja_maxima(
    venta: Pesos, envio: CentavosUSD, libras: Decimal, parametros: ParametrosCosto
) -> CentavosUSD:
    """Puja máxima y techo de ofertas: baja al dólar entero para nunca pasarse del máximo."""
    exacto = precio_maximo_exacto(venta, envio, libras, parametros)
    dolares = int(exacto.to_integral_value(rounding=ROUND_FLOOR))
    return CentavosUSD(max(0, dolares) * 100)


def tope_busqueda(
    venta: Pesos, libras: Decimal, parametros: ParametrosCosto, oferta_inicial: Decimal
) -> TopesBusqueda:
    """Tope de búsqueda de una marca: precio máximo con envío 0.

    `venta` es el precio de venta para comprar más alto entre las condiciones que busco y
    `libras` el peso de su tipo más liviano. Para anuncios con Mejor oferta el tope se divide
    por el porcentaje de oferta inicial.
    """
    if not isinstance(oferta_inicial, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError("La oferta inicial debe ser Decimal")
    if not Decimal(0) < oferta_inicial <= _UNO:
        raise ValorInvalidoError("La oferta inicial debe estar entre 0 % (sin incluir) y 100 %")
    exacto = precio_maximo_exacto(venta, CentavosUSD(0), libras, parametros)
    con_oferta = exacto / oferta_inicial
    return TopesBusqueda(
        comprar_ahora_y_subasta=CentavosUSD(max(0, redondear_peso(exacto * _CIEN))),
        mejor_oferta=CentavosUSD(max(0, redondear_peso(con_oferta * _CIEN))),
    )
