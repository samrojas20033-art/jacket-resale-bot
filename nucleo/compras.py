"""Lo que cuesta una chaqueta ya comprada.

`costo_real = compra cobrada + parte del envío del casillero + otros costos`. Mientras no se
confirme lo cobrado, la compra es la estimada; lo que el usuario registra manda sobre ella.
"""

import re
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from nucleo.contabilidad import Cuenta
from nucleo.costos import ParametrosCosto
from nucleo.dinero import CentavosUSD, Pesos, ValorInvalidoError, redondear_peso, repartir
from nucleo.estados import Estado

MINIMO_PARA_APRENDER_RECARGO = 5
# Fuera de esto lo más seguro es que el cobro quedó mal escrito: no entra en el promedio.
RECARGO_CREIBLE = (Decimal("-0.05"), Decimal("0.10"))

_UNO = Decimal(1)
_CIEN = Decimal(100)
# Hasta tres cifras: «1.500» no se puede confundir con mil quinientas libras.
_SOLO_LIBRAS = re.compile(r"\d{1,3}(?:[.,]\d{1,2})?")


def leer_libras(texto: str) -> Decimal:
    """Un peso en libras: «4», «2,5» o «2.5». La coma y el punto son decimales."""
    limpio = texto.strip().removesuffix("lb").strip()
    if not _SOLO_LIBRAS.fullmatch(limpio) or not limpio.isascii():
        raise ValorInvalidoError(f"No entiendo este peso en libras: {texto!r}")
    libras = Decimal(limpio.replace(",", "."))
    if libras <= 0:
        raise ValorInvalidoError("El peso debe ser mayor que cero")
    return libras


def _exigir_valores(precio: CentavosUSD, envio: CentavosUSD) -> None:
    if precio.valor <= 0 or envio.valor < 0:
        raise ValorInvalidoError("El precio debe ser positivo y el envío no puede ser negativo")


def sales_tax_sugerido(precio: CentavosUSD, envio: CentavosUSD, tasa: Decimal) -> CentavosUSD:
    """El impuesto que se espera ver en el recibo, para prellenarlo al comprar."""
    _exigir_valores(precio, envio)
    return CentavosUSD(redondear_peso(Decimal(precio.valor + envio.valor) * tasa))


def _al_vendedor(
    precio: CentavosUSD, envio: CentavosUSD, tasa: Decimal, impuesto: CentavosUSD | None
) -> Decimal:
    """Dólares (sin redondear) que se pagan al vendedor. `impuesto`: el sales tax que confirmaste
    en dólares; sin él se calcula con la `tasa`."""
    _exigir_valores(precio, envio)
    base = Decimal(precio.valor + envio.valor)
    if impuesto is None:
        return base / _CIEN * (_UNO + tasa)
    if impuesto.valor < 0:
        raise ValorInvalidoError("El sales tax no puede ser negativo")
    return (base + impuesto.valor) / _CIEN


def compra_estimada(
    precio: CentavosUSD,
    envio: CentavosUSD,
    parametros: ParametrosCosto,
    *,
    sales_tax: CentavosUSD | None = None,
) -> Pesos:
    """`(precio + envío en EE. UU. + sales tax) × TRM × (1 + recargo)`."""
    usd = _al_vendedor(precio, envio, parametros.sales_tax, sales_tax)
    return Pesos(redondear_peso(usd * parametros.factor_tarjeta))


def recargo_real(
    cobrado: Pesos,
    precio: CentavosUSD,
    envio: CentavosUSD,
    parametros: ParametrosCosto,
    *,
    sales_tax: CentavosUSD | None = None,
) -> Decimal:
    """Lo que la tarjeta cobró sobre la TRM del día de la compra (fracción: 0,022 es 2,2 %).

    `parametros` lleva la TRM y el sales tax de esa compra. Puede salir negativo.
    """
    usd = _al_vendedor(precio, envio, parametros.sales_tax, sales_tax)
    return Decimal(cobrado.valor) / (usd * parametros.trm.valor) - _UNO


def es_recargo_creible(recargo: Decimal) -> bool:
    return RECARGO_CREIBLE[0] <= recargo <= RECARGO_CREIBLE[1]


def recargo_aprendido(recargos: Sequence[Decimal]) -> Decimal | None:
    """El porcentaje (2 es 2 %) que se usa con las compras confirmadas: su promedio, con dos
    decimales y nunca negativo. `None` mientras haya menos de las mínimas."""
    creibles = [r for r in recargos if es_recargo_creible(r)]
    if len(creibles) < MINIMO_PARA_APRENDER_RECARGO:
        return None
    promedio = sum(creibles, Decimal(0)) / len(creibles) * _CIEN
    return max(promedio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), Decimal(0))


def costo_real(
    compra: Pesos,
    parte_del_envio: Pesos,
    otros: Pesos = Pesos(0),  # noqa: B008 - Pesos es inmutable
) -> Pesos:
    if min(compra.valor, parte_del_envio.valor, otros.valor) < 0:
        raise ValorInvalidoError("Los costos no pueden ser negativos")
    return compra + parte_del_envio + otros


_EN_BOGOTA = (Estado.EN_INVENTARIO, Estado.PUBLICADA)
_EN_CAMINO = (
    Estado.COMPRADA,
    Estado.EN_CAMINO_CASILLERO,
    Estado.EN_CASILLERO,
    Estado.DESPACHADA,
)


def cuenta_del_costo(estado: Estado, antes_del_problema: Estado | None = None) -> Cuenta:
    """La cuenta donde está hoy el costo de una chaqueta comprada: ahí cae un ajuste."""
    donde = antes_del_problema if estado is Estado.CON_PROBLEMA else estado
    if donde in _EN_CAMINO:
        return Cuenta.MERCANCIA_EN_CAMINO
    if donde in _EN_BOGOTA:
        return Cuenta.INVENTARIO
    if donde is Estado.VENDIDA:
        return Cuenta.COSTO_DE_VENTAS
    if donde is Estado.REEMBOLSADA:
        return Cuenta.PERDIDAS
    raise ValorInvalidoError("Esa chaqueta no está comprada")


def repartir_compra(total: Pesos, precios: Sequence[CentavosUSD]) -> list[Pesos]:
    """Compra combinada: un solo cobro, repartido según el precio de cada chaqueta."""
    if len(precios) < 2:
        raise ValorInvalidoError("Una compra combinada lleva al menos dos chaquetas")
    if total.valor <= 0:
        raise ValorInvalidoError("El total cobrado debe ser mayor que cero")
    return [Pesos(p) for p in repartir(total.valor, [x.valor for x in precios])]
