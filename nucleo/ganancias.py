"""La lista de «Ganancia por venta» (puro): cada venta con su desglose, filtros y totales.

Una fila se puede guardar tal cual en el reporte de un mes cerrado y volver a leer.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields
from datetime import date
from decimal import Decimal

from nucleo.dinero import Pesos
from nucleo.fechas import Mes
from nucleo.ventas import Canal, GananciaVenta, ganancia_de_venta

_PESOS = (
    "precio",
    "domicilio_cobrado",
    "compra",
    "envio",
    "preparacion",
    "reembolsado",
    "costos_de_venta",
)


@dataclass(frozen=True, slots=True)
class VentaListada:
    """Una chaqueta vendida."""

    id: str
    fecha: date
    chaqueta: str
    marca: str
    canal: Canal
    precio: Pesos
    domicilio_cobrado: Pesos
    compra: Pesos
    envio: Pesos
    preparacion: Pesos
    reembolsado: Pesos
    costos_de_venta: Pesos
    estimada: bool  # el cobro de la compra o el envío siguen estimados
    devuelta: bool

    @property
    def costo(self) -> Pesos:
        return self.compra + self.envio + self.preparacion - self.reembolsado

    @property
    def ganancia(self) -> GananciaVenta | None:
        """`None` si el cliente la devolvió."""
        if self.devuelta:
            return None
        return ganancia_de_venta(
            self.precio,
            self.costo,
            domicilio_cobrado=self.domicilio_cobrado,
            costos_de_venta=self.costos_de_venta,
        )

    def a_dict(self) -> dict[str, object]:
        datos = asdict(self)
        datos["fecha"] = self.fecha.isoformat()
        datos["canal"] = self.canal.value
        for campo in _PESOS:
            datos[campo] = getattr(self, campo).valor
        return datos

    @classmethod
    def de_dict(cls, datos: dict[str, object]) -> VentaListada:
        valores = {f.name: datos[f.name] for f in fields(cls)}
        valores["fecha"] = date.fromisoformat(str(valores["fecha"]))
        valores["canal"] = Canal(str(valores["canal"]))
        for campo in _PESOS:
            valores[campo] = Pesos(int(str(valores[campo])))
        return cls(**valores)  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class Totales:
    """Sin las devueltas. Los márgenes son fracciones del total; `None` sin ventas."""

    cuantas: int
    precio: Pesos
    domicilio_cobrado: Pesos
    costo: Pesos
    costos_de_venta: Pesos
    ganancia: Pesos
    sobre_la_venta: Decimal | None
    sobre_lo_invertido: Decimal | None


def totales(ventas: Sequence[VentaListada]) -> Totales:
    cuentan = [v for v in ventas if not v.devuelta]

    def suma(montos: Sequence[Pesos]) -> Pesos:
        return Pesos(sum(m.valor for m in montos))

    precio = suma([v.precio for v in cuentan])
    costo = suma([v.costo for v in cuentan])
    costos = suma([v.costos_de_venta for v in cuentan])
    domicilio = suma([v.domicilio_cobrado for v in cuentan])
    ganancia = precio + domicilio - costo - costos
    invertido = (costo + costos).valor
    return Totales(
        len(cuentan),
        precio,
        domicilio,
        costo,
        costos,
        ganancia,
        Decimal(ganancia.valor) / precio.valor if precio.valor > 0 else None,
        Decimal(ganancia.valor) / invertido if invertido > 0 else None,
    )


def filtrar(
    ventas: Sequence[VentaListada],
    *,
    mes: Mes | None = None,
    marca: str | None = None,
    canal: Canal | None = None,
) -> list[VentaListada]:
    """Cada filtro en `None` no filtra."""
    return [
        v
        for v in ventas
        if (mes is None or mes.contiene(v.fecha))
        and (marca is None or v.marca == marca)
        and (canal is None or v.canal is canal)
    ]
