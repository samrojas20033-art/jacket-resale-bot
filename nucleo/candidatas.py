"""Análisis de una candidata: costo, precio máximo, ofertas sugeridas, ganancia y estado.

Todo es puro (sin base de datos ni panel): recibe lo que el usuario escribió o leyó del link y los
parámetros de la configuración, y devuelve lo que el panel muestra.

Reglas (sección 5 del prompt):
- Una marca que no está en la lista queda excluida; una de la lista sin precio de referencia
  queda marcada así y no tiene precio de venta, puntaje, alertas ni recomendaciones de compra.
- Precio de venta esperado = precio inicial de la marca (o el propio de su tipo, si lo tiene y
  el tipo está confirmado) × (1 + ajuste por condición). Si queda
  por debajo del mínimo esperado, la chaqueta queda excluida.
- Las decisiones usan el costo exacto; lo que se muestra va redondeado.
- Las alertas de falsificación solo señalan: no descartan.
- El puntaje y «revisar autenticidad» salen solo cuando se conocen los datos del anuncio
  (`senales`), y solo en marcas con precio de referencia.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from nucleo.costos import (
    CostoCompra,
    ParametrosCosto,
    calcular_costo,
    ganancia,
    margen,
    precio_maximo,
    puja_maxima,
)
from nucleo.dinero import CentavosUSD, Pesos, ValorInvalidoError, redondear_peso
from nucleo.marcas import (
    AlertaFalsificacion,
    Catalogo,
    Clasificacion,
    Condicion,
    ParametrosFalsificacion,
    Referencia,
    alerta_falsificacion,
    excluida_por_precio_bajo,
)
from nucleo.ofertas import (
    Escalera,
    Evaluacion,
    ParametrosOferta,
    TipoAnuncio,
    escalera_ofertas,
    evaluar_anuncio,
)
from nucleo.puntaje import ParametrosPuntaje, Puntaje, SenalesAnuncio, calcular_puntaje, pocas_fotos

EstadoCandidata = Literal[
    "califica",
    "supera_tope",
    "solo_con_oferta",
    "no_califica",
    "sin_referencia",
    "marca_fuera_de_lista",
    "precio_venta_bajo",
]

_UNO = Decimal(1)


@dataclass(frozen=True, slots=True)
class EntradaCandidata:
    """Lo que se sabe del anuncio. `ajuste_condicion` es una fracción (0,05 = +5 %)."""

    marca: str
    talla: str
    condicion: Condicion
    tipo: TipoAnuncio
    precio: CentavosUSD
    envio: CentavosUSD
    libras: Decimal
    ajuste_condicion: Decimal = Decimal(0)
    referencia: Referencia | None = None  # mediana de anuncios parecidos
    senales: SenalesAnuncio | None = None
    tipo_chaqueta: str | None = None  # solo si está confirmado: puede tener precio propio

    def __post_init__(self) -> None:
        if self.precio.valor <= 0:
            raise ValorInvalidoError("El precio del anuncio debe ser mayor que cero")
        if self.envio.valor < 0:
            raise ValorInvalidoError("El envío no puede ser negativo")
        if not isinstance(self.libras, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError("Las libras deben ser Decimal")
        if self.libras <= 0:
            raise ValorInvalidoError("El peso debe ser mayor que cero")
        if not isinstance(self.ajuste_condicion, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError("El ajuste por condición debe ser Decimal")


@dataclass(frozen=True, slots=True)
class AnalisisCandidata:
    """Resultado del análisis. Sin precio de referencia solo hay costo (lo demás es `None`)."""

    estado: EstadoCandidata
    clasificacion: Clasificacion
    costo: CostoCompra
    venta_esperada: Pesos | None
    precio_maximo: CentavosUSD | None
    puja_maxima: CentavosUSD | None
    evaluacion: Evaluacion | None
    escalera: Escalera | None
    ganancia: Pesos | None
    margen: Decimal | None
    alerta: AlertaFalsificacion | None
    avisos: tuple[str, ...]
    puntaje: Puntaje | None = None
    revisar_autenticidad: bool = False  # pocas fotos

    @property
    def necesita_revision(self) -> bool:
        """Hay una alerta de autenticidad: se muestra como "Revisar"."""
        return self.alerta is not None or self.revisar_autenticidad


def venta_esperada(precio_inicial: Pesos, ajuste_condicion: Decimal) -> Pesos:
    """`precio inicial de la marca × (1 + ajuste por condición)`, al peso (mitad hacia arriba)."""
    exacto = Decimal(precio_inicial.valor) * (_UNO + ajuste_condicion)
    return Pesos(max(0, redondear_peso(exacto)))


def _avisos_de_talla(clasificacion: Clasificacion, talla: str) -> tuple[str, ...]:
    marca = clasificacion.marca
    if marca is None or marca.equivalencia(talla) is not None:
        return ()
    return (f"La talla {talla!r} no equivale a M ni a L según la guía de {marca.nombre}.",)


def analizar(
    entrada: EntradaCandidata,
    *,
    catalogo: Catalogo,
    costos: ParametrosCosto,
    ofertas: ParametrosOferta,
    falsificacion: ParametrosFalsificacion,
    venta_minima: Pesos,
    incluir_nuevas: bool = True,
    parametros_puntaje: ParametrosPuntaje | None = None,
) -> AnalisisCandidata:
    """Calcula todo lo que el panel muestra de una candidata."""
    clasificacion = catalogo.clasificar(entrada.marca)
    costo_lista = calcular_costo(entrada.precio, entrada.envio, entrada.libras, costos)
    avisos = list(_avisos_de_talla(clasificacion, entrada.talla))
    if entrada.condicion == "nueva" and not incluir_nuevas:
        avisos.append("Tu configuración dice que no incluyas chaquetas nuevas.")

    def sin_calculos(estado: EstadoCandidata) -> AnalisisCandidata:
        return AnalisisCandidata(
            estado, clasificacion, costo_lista, None, None, None, None, None, None, None, None,
            tuple(avisos),
        )  # fmt: skip

    marca = clasificacion.marca
    if clasificacion.estado == "excluida":
        avisos.append("La marca no está en tu lista: ¿quieres agregarla en Configuración?")
        return sin_calculos("marca_fuera_de_lista")
    precio_de_venta = None if marca is None else marca.precio_de_venta(entrada.tipo_chaqueta)
    if marca is None or precio_de_venta is None:
        avisos.append(
            "Define el precio de esta marca en Configuración para recibir recomendaciones."
        )
        return sin_calculos("sin_referencia")

    venta = venta_esperada(precio_de_venta, entrada.ajuste_condicion)
    if excluida_por_precio_bajo(venta, venta_minima):
        avisos.append("El precio de venta esperado está por debajo de tu mínimo.")
        return AnalisisCandidata(
            "precio_venta_bajo", clasificacion, costo_lista, venta, None, None, None, None,
            None, None, None, tuple(avisos),
        )  # fmt: skip

    evaluacion = evaluar_anuncio(
        entrada.precio, entrada.envio, entrada.libras, venta, entrada.tipo, costos, ofertas
    )
    escalera = (
        escalera_ofertas(entrada.precio, entrada.envio, entrada.libras, venta, costos, ofertas)
        if entrada.tipo == "mejor_oferta"
        else None
    )
    alerta = alerta_falsificacion(
        entrada.precio, entrada.condicion, marca, entrada.referencia, falsificacion
    )
    margen_obtenido = margen(venta, evaluacion.costo)
    puntaje: Puntaje | None = None
    revisar_autenticidad = False
    if entrada.senales is not None:
        reglas = parametros_puntaje or ParametrosPuntaje()
        puntaje = calcular_puntaje(margen_obtenido, entrada.senales, alerta is not None, reglas)
        revisar_autenticidad = pocas_fotos(entrada.senales.fotos, reglas)

    estado: EstadoCandidata
    if evaluacion.resultado == "excluida":
        estado = "no_califica"
    elif evaluacion.resultado == "solo_con_oferta":
        estado = "solo_con_oferta"
    else:
        estado = "califica"
    if estado != "no_califica" and evaluacion.supera_tope:
        estado = "supera_tope"

    return AnalisisCandidata(
        estado=estado,
        clasificacion=clasificacion,
        costo=evaluacion.costo,
        venta_esperada=venta,
        precio_maximo=precio_maximo(venta, entrada.envio, entrada.libras, costos),
        puja_maxima=puja_maxima(venta, entrada.envio, entrada.libras, costos),
        evaluacion=evaluacion,
        escalera=escalera,
        ganancia=ganancia(venta, evaluacion.costo),
        margen=margen_obtenido,
        alerta=alerta,
        avisos=tuple(avisos),
        puntaje=puntaje,
        revisar_autenticidad=revisar_autenticidad,
    )
