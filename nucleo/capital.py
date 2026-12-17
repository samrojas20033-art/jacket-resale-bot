"""Capital de trabajo, dinero disponible y alerta de capital insuficiente.

`capital_de_trabajo = aportes_totales − retiros + utilidades_anteriores + utilidad_neta_acumulada`.
El capital inicial es el primer aporte: ya está dentro de `aportes_totales`, no se suma aparte.
`disponible = capital_de_trabajo − invertido − comprometido`.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from nucleo.dinero import Pesos, ValorInvalidoError
from nucleo.estados import Estado

# Una oferta o puja solo ata plata mientras puede terminar en compra.
_COMPROMETEN = frozenset({Estado.OFERTA_PENDIENTE, Estado.PUJA_ACTIVA})


def _exigir_no_negativo(monto: Pesos, nombre: str) -> None:
    if monto.valor < 0:
        raise ValorInvalidoError(f"{nombre} no puede ser negativo")


@dataclass(frozen=True, slots=True)
class ControlCapital:
    """Qué pasaría con el disponible al registrar una oferta, puja o compra."""

    disponible_actual: Pesos
    disponible_despues: Pesos
    capital_insuficiente: bool


def capital_de_trabajo(
    aportes_totales: Pesos,
    retiros: Pesos,
    utilidades_anteriores: Pesos,
    utilidad_neta_acumulada: Pesos,
) -> Pesos:
    """El patrimonio del negocio. Las utilidades (anteriores o del período) pueden ser pérdidas."""
    _exigir_no_negativo(aportes_totales, "Los aportes totales")
    _exigir_no_negativo(retiros, "Los retiros")
    return aportes_totales - retiros + utilidades_anteriores + utilidad_neta_acumulada


def invertido(mercancia_en_camino: Pesos, inventario: Pesos, envios_sin_vender: Pesos) -> Pesos:
    """Lo ya pagado por las chaquetas sin vender: lo que figura en mercancía en camino e
    inventario, menos su envío del casillero que todavía no se paga.

    El envío pendiente de una chaqueta ya vendida no va aquí: su costo ya salió del inventario.
    """
    pagado = mercancia_en_camino + inventario - envios_sin_vender
    _exigir_no_negativo(pagado, "Lo invertido")
    return pagado


def envios_por_cubrir(
    mercancia_en_camino: Pesos, inventario: Pesos, envios_sin_vender: Pesos
) -> Pesos:
    """La parte de los envíos por pagar que todavía ata plata.

    Si un reembolso dejó las chaquetas costando menos que el envío que se debe, lo que ya te
    devolvieron cubre el resto: nunca pasa de lo que cuestan.
    """
    return min(envios_sin_vender, mercancia_en_camino + inventario)


def comprometido(
    ofertas_y_pujas: Iterable[tuple[Estado, Pesos]], envios_sin_vender: Pesos
) -> Pesos:
    """Costo puesto en Bogotá de las ofertas pendientes y las pujas no superadas, más los envíos
    por pagar de las chaquetas compradas y sin vender."""
    _exigir_no_negativo(envios_sin_vender, "Los envíos por pagar")
    total = envios_sin_vender
    for estado, costo in ofertas_y_pujas:
        _exigir_no_negativo(costo, "El costo de una oferta o puja")
        if estado in _COMPROMETEN:
            total += costo
    return total


def disponible(capital: Pesos, invertido: Pesos, comprometido: Pesos) -> Pesos:
    """Lo que queda libre: puede salir negativo (es justo lo que la alerta avisa)."""
    _exigir_no_negativo(invertido, "Lo invertido")
    _exigir_no_negativo(comprometido, "Lo comprometido")
    return capital - invertido - comprometido


def control_capital(
    capital: Pesos, invertido: Pesos, comprometido: Pesos, nueva_compra: Pesos
) -> ControlCapital:
    """Alerta si, tras la nueva oferta, puja o compra (costo puesto en Bogotá), el disponible
    queda en negativo. Quedar en cero justo no alerta."""
    _exigir_no_negativo(nueva_compra, "La nueva compra")
    actual = disponible(capital, invertido, comprometido)
    despues = actual - nueva_compra
    return ControlCapital(actual, despues, despues.valor < 0)
