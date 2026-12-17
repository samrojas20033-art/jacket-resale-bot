"""Marcas, tallas equivalentes y alerta de posible falsificación.

- Una marca que no está en la lista queda excluida.
- Una marca de la lista sin precio de referencia se marca así y no tiene puntaje, alertas ni
  recomendaciones de compra hasta que se defina su precio.
- Las alertas de falsificación solo señalan el anuncio: no lo descartan.
"""

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from nucleo.dinero import CentavosUSD, Pesos, ValorInvalidoError

EstadoMarca = Literal["excluida", "sin_precio_referencia", "con_precio"]
Condicion = Literal["nueva", "usada"]
MotivoFalsificacion = Literal["bajo_minimo_creible", "bajo_mediana"]

ALERTA_FALSIFICACION = "posible falsificación — revisar"

_DOS = Decimal(2)


def normalizar_nombre(texto: str) -> str:
    """Minúsculas, sin acentos, espacios ni signos: "Arc’teryx" y "ARC TERYX" son la misma marca."""
    sin_acentos = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sin_acentos.casefold() if c.isalnum() and c.isascii())


def _normalizar_talla(texto: str) -> str:
    limpio = normalizar_nombre(texto)
    for prefijo in ("size", "talla"):
        limpio = limpio.removeprefix(prefijo)
    return limpio


@dataclass(frozen=True, slots=True)
class Marca:
    """Una marca de la lista, con lo que se sabe de ella (los datos salen de la configuración)."""

    nombre: str
    precio_inicial: Pesos | None
    tipos: tuple[str, ...] = ()
    nombre_ebay: str | None = None
    tallas_m: tuple[str, ...] = ()
    tallas_l: tuple[str, ...] = ()
    precio_minimo_creible: CentavosUSD | None = None
    lista_chequeo: tuple[str, ...] = ()
    precios_por_tipo: tuple[tuple[str, Pesos], ...] = ()  # lo que se vende distinto
    hashtags: tuple[str, ...] = ()  # los de esta marca para Instagram

    def __post_init__(self) -> None:
        if not normalizar_nombre(self.nombre):
            raise ValorInvalidoError("La marca necesita un nombre")
        if self.precio_inicial is not None and self.precio_inicial.valor <= 0:
            raise ValorInvalidoError("El precio inicial de la marca debe ser mayor que cero")
        if self.precio_minimo_creible is not None and self.precio_minimo_creible.valor <= 0:
            raise ValorInvalidoError("El precio mínimo creíble debe ser mayor que cero")
        if any(precio.valor <= 0 for _, precio in self.precios_por_tipo):
            raise ValorInvalidoError("El precio de venta de un tipo debe ser mayor que cero")

    def precio_de_venta(self, tipo: str | None) -> Pesos | None:
        """El precio de venta de ese tipo de chaqueta, o el de la marca si no tiene uno propio
        o el tipo no se conoce. Nada si la marca no tiene precio de referencia."""
        if self.precio_inicial is None or tipo is None:
            return self.precio_inicial
        return dict(self.precios_por_tipo).get(tipo, self.precio_inicial)

    def equivalencia(self, talla: str) -> Literal["M", "L"] | None:
        """Si la talla escrita equivale a M o a L según esta marca (M se revisa primero)."""
        buscada = _normalizar_talla(talla)
        if not buscada:
            return None
        if buscada in {_normalizar_talla(t) for t in self.tallas_m}:
            return "M"
        if buscada in {_normalizar_talla(t) for t in self.tallas_l}:
            return "L"
        return None

    def talla_aceptada(self, talla: str) -> bool:
        return self.equivalencia(talla) is not None


@dataclass(frozen=True, slots=True)
class Clasificacion:
    estado: EstadoMarca
    marca: Marca | None

    @property
    def con_puntaje(self) -> bool:
        """Solo las marcas con precio de referencia tienen puntaje, alertas y recomendaciones."""
        return self.estado == "con_precio"

    @property
    def etiqueta(self) -> str:
        if self.estado == "sin_precio_referencia":
            return "sin precio de referencia"
        if self.estado == "excluida":
            return "marca fuera de la lista"
        return ""


class Catalogo:
    """La lista editable de marcas."""

    def __init__(self, marcas: Iterable[Marca]) -> None:
        self._marcas = tuple(marcas)
        self._por_nombre: dict[str, Marca] = {}
        for marca in self._marcas:
            clave = normalizar_nombre(marca.nombre)
            if clave in self._por_nombre:
                raise ValorInvalidoError(f"La marca {marca.nombre!r} está repetida")
            self._por_nombre[clave] = marca

    @property
    def marcas(self) -> tuple[Marca, ...]:
        return self._marcas

    def con_precio(self) -> tuple[Marca, ...]:
        """Las marcas que se buscan automáticamente."""
        return tuple(m for m in self._marcas if m.precio_inicial is not None)

    def clasificar(self, nombre: str) -> Clasificacion:
        marca = self._por_nombre.get(normalizar_nombre(nombre))
        if marca is None:
            return Clasificacion("excluida", None)
        if marca.precio_inicial is None:
            return Clasificacion("sin_precio_referencia", marca)
        return Clasificacion("con_precio", marca)


def excluida_por_precio_bajo(precio_venta_esperado: Pesos, minimo_esperado: Pesos) -> bool:
    """Una chaqueta con precio de venta esperado por debajo del mínimo queda excluida."""
    return precio_venta_esperado < minimo_esperado


@dataclass(frozen=True, slots=True)
class ParametrosFalsificacion:
    """Alerta por mediana: por debajo del 40 % de la mediana, con al menos 5 anuncios parecidos."""

    fraccion_mediana: Decimal = Decimal("0.40")
    minimo_anuncios: int = 5
    por_mediana: bool = True  # cada motivo se puede apagar en Configuración
    por_precio_minimo: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.fraccion_mediana, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError("La fracción de la mediana debe ser Decimal")
        if isinstance(self.minimo_anuncios, bool) or not isinstance(self.minimo_anuncios, int):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError("El mínimo de anuncios debe ser un número entero")
        if not Decimal(0) < self.fraccion_mediana <= Decimal(1):
            raise ValorInvalidoError("La fracción de la mediana debe estar entre 0 y 1")
        if self.minimo_anuncios < 1:
            raise ValorInvalidoError("Hace falta al menos 1 anuncio parecido")


@dataclass(frozen=True, slots=True)
class AlertaFalsificacion:
    mensaje: str
    motivos: tuple[MotivoFalsificacion, ...]


def mediana(precios: Sequence[CentavosUSD]) -> Decimal:
    """Mediana en centavos (con cantidad par, el promedio de los dos del medio)."""
    if not precios:
        raise ValorInvalidoError("No hay precios para calcular la mediana")
    ordenados = sorted(p.valor for p in precios)
    medio, resto = divmod(len(ordenados), 2)
    if resto:
        return Decimal(ordenados[medio])
    return (Decimal(ordenados[medio - 1]) + Decimal(ordenados[medio])) / _DOS


@dataclass(frozen=True, slots=True)
class Referencia:
    """Lo único que queda de la consulta diaria: la mediana y cuántos anuncios entraron."""

    mediana: CentavosUSD
    anuncios: int

    def __post_init__(self) -> None:
        if self.mediana.valor <= 0 or self.anuncios < 1:
            raise ValorInvalidoError("Una referencia necesita una mediana y anuncios")

    @classmethod
    def de(cls, precios: Sequence[CentavosUSD]) -> Referencia:
        """La mediana al centavo (mitad hacia arriba)."""
        exacta = mediana(precios).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        return cls(CentavosUSD(int(exacta)), len(precios))


def alerta_falsificacion(
    precio: CentavosUSD,
    condicion: Condicion,
    marca: Marca,
    referencia: Referencia | None,
    parametros: ParametrosFalsificacion,
) -> AlertaFalsificacion | None:
    """Alerta si una nueva está por debajo del precio mínimo creíble de su marca, o si cualquier
    anuncio está por debajo del 40 % de la mediana de anuncios parecidos (misma marca, tipo y
    condición; al menos 5). `precio` es el del artículo, sin envío."""
    motivos: list[MotivoFalsificacion] = []
    minimo = marca.precio_minimo_creible
    if (
        parametros.por_precio_minimo
        and condicion == "nueva"
        and minimo is not None
        and precio < minimo
    ):
        motivos.append("bajo_minimo_creible")
    if (
        parametros.por_mediana
        and referencia is not None
        and referencia.anuncios >= parametros.minimo_anuncios
        and Decimal(precio.valor) < Decimal(referencia.mediana.valor) * parametros.fraccion_mediana
    ):
        motivos.append("bajo_mediana")
    if not motivos:
        return None
    return AlertaFalsificacion(ALERTA_FALSIFICACION, tuple(motivos))
