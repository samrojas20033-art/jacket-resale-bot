"""Las cuentas de «Resumen»: cómo va lo vendido, lo que está guardado y las ofertas.

Las ventas que el cliente devolvió no se pasan aquí. Los márgenes, rendimientos y porcentajes son
fracciones (0,431 es 43,1 %) y los promedios son simples: cada chaqueta pesa igual.
"""

from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from nucleo.dinero import CentavosUSD, Pesos, ValorInvalidoError
from nucleo.negociacion import Evento, Tipo
from nucleo.ventas import Canal, MedioPago

_DECIMA = Decimal("0.1")

# Aprendizaje de ofertas (sección 5): la sugerencia se mueve de a 5 puntos entre 40 % y 80 %.
_ACEPTAN_MUCHO = Decimal("0.50")
_ACEPTAN_POCO = Decimal("0.10")
_PASO = Decimal("0.05")
_MINIMA = Decimal("0.40")
_MAXIMA = Decimal("0.80")

# (desde, hasta) en días en casa; el último tramo no tiene fin.
_TRAMOS: tuple[tuple[int, int | None], ...] = ((0, 14), (15, 30), (31, 45), (46, None))


@dataclass(frozen=True, slots=True)
class Vendida:
    marca: str
    modelo: str | None
    canal: Canal
    medio: MedioPago
    precio: Pesos
    ganancia: Pesos
    margen_sobre_la_venta: Decimal
    margen_sobre_lo_invertido: Decimal
    dias_desde_la_compra: int


@dataclass(frozen=True, slots=True)
class Ventas:
    """Sin ventas, los promedios van vacíos."""

    cuantas: int
    vendido: Pesos
    ganancia: Pesos
    dias_de_rotacion: Decimal | None
    margen_sobre_la_venta: Decimal | None
    margen_sobre_lo_invertido: Decimal | None


@dataclass(frozen=True, slots=True)
class Grupo[T: Hashable]:
    """Las ventas de una marca, un modelo, un canal o un medio de pago."""

    que: T
    cuantas: int
    vendido: Pesos
    ganancia: Pesos
    margen_sobre_lo_invertido: Decimal


@dataclass(frozen=True, slots=True)
class Tramo:
    """Lo que hay en casa con una antigüedad entre `desde` y `hasta` días."""

    desde: int
    hasta: int | None
    cuantas: int
    costo: Pesos


@dataclass(frozen=True, slots=True)
class Ofertada:
    """Un anuncio por el que ofertaste: sus pasos y el precio de lista que tenías delante."""

    fecha: date  # la de tu primera oferta
    precio_lista: CentavosUSD
    historia: tuple[Evento, ...]


@dataclass(frozen=True, slots=True)
class Ofertas:
    cuantas: int
    aceptadas: int  # terminaron en trato
    precio_sobre_lista: Decimal | None  # el promedio de lo pactado en las aceptadas
    recientes: int  # las de la ventana del aprendizaje
    primera_aceptada: int  # de las recientes
    minimo_para_aprender: int
    sugerida: Decimal | None  # la nueva oferta inicial; nunca se aplica sola


def _promedio(valores: Sequence[Decimal]) -> Decimal | None:
    return sum(valores, Decimal(0)) / len(valores) if valores else None


def _suma(montos: Iterable[Pesos]) -> Pesos:
    return Pesos(sum(m.valor for m in montos))


def ventas(vendidas: Sequence[Vendida]) -> Ventas:
    dias = _promedio([Decimal(v.dias_desde_la_compra) for v in vendidas])
    return Ventas(
        len(vendidas),
        _suma(v.precio for v in vendidas),
        _suma(v.ganancia for v in vendidas),
        None if dias is None else dias.quantize(_DECIMA, rounding=ROUND_HALF_UP),
        _promedio([v.margen_sobre_la_venta for v in vendidas]),
        _promedio([v.margen_sobre_lo_invertido for v in vendidas]),
    )


def _agrupar[T: Hashable](
    vendidas: Iterable[Vendida], clave: Callable[[Vendida], T | None]
) -> list[Grupo[T]]:
    grupos: dict[T, list[Vendida]] = {}
    for venta in vendidas:
        que = clave(venta)
        if que is not None:
            grupos.setdefault(que, []).append(venta)
    resultado: list[Grupo[T]] = []
    for que, suyas in grupos.items():
        margenes = [v.margen_sobre_lo_invertido for v in suyas]
        resultado.append(
            Grupo(
                que,
                len(suyas),
                _suma(v.precio for v in suyas),
                _suma(v.ganancia for v in suyas),
                sum(margenes, Decimal(0)) / len(margenes),
            )
        )
    return resultado


def _por_ganancia[T: Hashable](grupos: list[Grupo[T]]) -> tuple[Grupo[T], ...]:
    return tuple(sorted(grupos, key=lambda g: (-g.ganancia.valor, -g.cuantas, str(g.que))))


def _por_vendido[T: Hashable](grupos: list[Grupo[T]]) -> tuple[Grupo[T], ...]:
    return tuple(sorted(grupos, key=lambda g: (-g.vendido.valor, -g.cuantas, str(g.que))))


def marcas_rentables(vendidas: Sequence[Vendida]) -> tuple[Grupo[str], ...]:
    """La que más ganancia ha dejado, primero."""
    return _por_ganancia(_agrupar(vendidas, lambda v: v.marca))


def modelos_rentables(vendidas: Sequence[Vendida]) -> tuple[Grupo[tuple[str, str]], ...]:
    """Cada modelo con su marca. Las ventas sin modelo no entran."""
    return _por_ganancia(_agrupar(vendidas, lambda v: (v.marca, v.modelo) if v.modelo else None))


def por_canal(vendidas: Sequence[Vendida]) -> tuple[Grupo[Canal], ...]:
    return _por_vendido(_agrupar(vendidas, lambda v: v.canal))


def por_medio(vendidas: Sequence[Vendida]) -> tuple[Grupo[MedioPago], ...]:
    return _por_vendido(_agrupar(vendidas, lambda v: v.medio))


def antiguedad(en_casa: Iterable[tuple[int, Pesos]]) -> tuple[Tramo, ...]:
    """El capital quieto en casa según los días que lleva (días, costo de cada chaqueta)."""
    piezas = list(en_casa)
    if any(dias < 0 for dias, _ in piezas):
        raise ValorInvalidoError("Los días en casa no pueden ser negativos")
    tramos: list[Tramo] = []
    for desde, hasta in _TRAMOS:
        costos = [c for d, c in piezas if d >= desde and (hasta is None or d <= hasta)]
        tramos.append(Tramo(desde, hasta, len(costos), _suma(costos)))
    return tuple(tramos)


def venta_probable(esperada: Pesos | None, vigente: Pesos | None) -> Pesos | None:
    """En cuánto se espera vender: lo previsto al comprar o, si el precio publicado ya bajó de
    eso, el publicado."""
    conocidos = [p for p in (esperada, vigente) if p is not None]
    return min(conocidos, key=lambda p: p.valor) if conocidos else None


def _trato(historia: Sequence[Evento]) -> CentavosUSD | None:
    return next((e.monto for e in historia if e.tipo is Tipo.ACEPTADA), None)


def _primera_aceptada(historia: Sequence[Evento]) -> bool:
    """La respuesta a tu primera oferta fue «Aceptada»."""
    for numero, evento in enumerate(historia):
        if evento.tipo is Tipo.OFERTA:
            siguiente = historia[numero + 1 : numero + 2]
            return bool(siguiente) and siguiente[0].tipo is Tipo.ACEPTADA
    return False


def sugerir_oferta_inicial(
    ofertados: int, primera_aceptada: int, actual: Decimal, minimo: int
) -> Decimal | None:
    """La oferta inicial que conviene probar, o nada si no hay motivo para cambiarla."""
    if not 0 <= primera_aceptada <= ofertados:
        raise ValorInvalidoError("Las aceptadas no pueden pasar de las ofertadas")
    if ofertados == 0 or ofertados < minimo:
        return None
    aceptacion = Decimal(primera_aceptada) / ofertados
    if aceptacion > _ACEPTAN_MUCHO:
        nueva = max(min(actual - _PASO, _MAXIMA), _MINIMA)
        return nueva if nueva < actual else None
    if aceptacion < _ACEPTAN_POCO:
        nueva = min(max(actual + _PASO, _MINIMA), _MAXIMA)
        return nueva if nueva > actual else None
    return None


def ofertas(
    ofertadas: Sequence[Ofertada], hoy: date, *, actual: Decimal, minimo: int, dias: int
) -> Ofertas:
    """`actual`: tu oferta inicial de hoy, como fracción. `dias`: la ventana del aprendizaje."""
    pactos: list[Decimal] = []
    for una in ofertadas:
        if una.precio_lista.valor <= 0:
            raise ValorInvalidoError("El precio de lista debe ser mayor que cero")
        monto = _trato(una.historia)
        if monto is not None:
            pactos.append(Decimal(monto.valor) / una.precio_lista.valor)
    desde = hoy - timedelta(days=dias)
    recientes = [o for o in ofertadas if o.fecha > desde]
    primeras = sum(_primera_aceptada(o.historia) for o in recientes)
    return Ofertas(
        len(ofertadas),
        len(pactos),
        _promedio(pactos),
        len(recientes),
        primeras,
        minimo,
        sugerir_oferta_inicial(len(recientes), primeras, actual, minimo),
    )
