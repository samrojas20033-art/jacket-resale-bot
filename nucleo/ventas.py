"""Lo que deja una venta y cuánta plata entra a la caja en el momento.

Lo que no entra queda como saldo por cobrar. En contraentrega el cliente le paga a la
transportadora y ella entrega la plata después, así que al vender no entra nada. Nequi y las
transferencias solo cuentan si el usuario vio la plata en su aplicación.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from nucleo.dinero import Pesos, ValorInvalidoError, repartir

_CERO = Pesos(0)


class MedioPago(StrEnum):
    NEQUI = "nequi"
    TRANSFERENCIA = "transferencia"
    EFECTIVO = "efectivo"
    CONTRAENTREGA = "contraentrega"
    OTRO = "otro"


_HAY_QUE_VER_LA_PLATA = frozenset({MedioPago.NEQUI, MedioPago.TRANSFERENCIA})


class TipoPreparacion(StrEnum):
    """Lo que se le hace a una chaqueta antes de venderla."""

    LIMPIEZA = "limpieza"
    REENCERADO = "reencerado"
    REPARACION = "reparacion"
    OTRO = "otro"


_NOMBRES_PREPARACION: dict[TipoPreparacion, str] = {
    TipoPreparacion.LIMPIEZA: "Limpieza",
    TipoPreparacion.REENCERADO: "Re-encerado",
    TipoPreparacion.REPARACION: "Reparación",
    TipoPreparacion.OTRO: "Otro",
}


def nombre_de_la_preparacion(tipo: TipoPreparacion) -> str:
    return _NOMBRES_PREPARACION[tipo]


class Canal(StrEnum):
    INSTAGRAM = "instagram"
    MARKETPLACE = "marketplace"
    GRUPO = "grupo"
    PERFIL_FACEBOOK = "perfil_facebook"
    WHATSAPP = "whatsapp"
    REFERIDO = "referido"
    ENCARGO = "encargo"


_NOMBRES_CANAL: dict[Canal, str] = {
    Canal.INSTAGRAM: "Instagram",
    Canal.MARKETPLACE: "Marketplace",
    Canal.GRUPO: "Grupo",
    Canal.PERFIL_FACEBOOK: "Perfil de Facebook",
    Canal.WHATSAPP: "WhatsApp",
    Canal.REFERIDO: "Referido",
    Canal.ENCARGO: "Encargo",
}

_NOMBRES_MEDIO: dict[MedioPago, str] = {
    MedioPago.NEQUI: "Nequi",
    MedioPago.TRANSFERENCIA: "Transferencia",
    MedioPago.EFECTIVO: "Efectivo",
    MedioPago.CONTRAENTREGA: "Contraentrega",
    MedioPago.OTRO: "Otro",
}


def nombre_del_canal(canal: Canal) -> str:
    return _NOMBRES_CANAL[canal]


def nombre_del_medio(medio: MedioPago) -> str:
    return _NOMBRES_MEDIO[medio]


def hay_que_ver_la_plata(medio: MedioPago) -> bool:
    return medio in _HAY_QUE_VER_LA_PLATA


@dataclass(frozen=True, slots=True)
class GananciaVenta:
    """Los márgenes son fracciones (0,431 es 43,1 %)."""

    neta: Pesos
    sobre_la_venta: Decimal
    sobre_lo_invertido: Decimal


def ganancia_de_venta(
    precio: Pesos,
    costo_real: Pesos,
    *,
    domicilio_cobrado: Pesos = _CERO,
    costos_de_venta: Pesos = _CERO,
) -> GananciaVenta:
    """`precio + domicilio cobrado − costo real − costos de venta`."""
    if precio.valor <= 0 or costo_real.valor <= 0:
        raise ValorInvalidoError("El precio y el costo deben ser mayores que cero")
    if domicilio_cobrado.valor < 0 or costos_de_venta.valor < 0:
        raise ValorInvalidoError("El domicilio y los costos de venta no pueden ser negativos")
    neta = precio + domicilio_cobrado - costo_real - costos_de_venta
    return GananciaVenta(
        neta,
        Decimal(neta.valor) / precio.valor,
        Decimal(neta.valor) / (costo_real + costos_de_venta).valor,
    )


def cobrado_al_vender(
    medio: MedioPago, total: Pesos, quedo_debiendo: Pesos, *, vi_la_plata: bool
) -> Pesos:
    """Lo que entra a la caja ya. `total` es el precio más el domicilio cobrado."""
    if total.valor <= 0 or not 0 <= quedo_debiendo.valor <= total.valor:
        raise ValorInvalidoError("Lo que quedó debiendo debe estar entre cero y el total")
    if medio is MedioPago.CONTRAENTREGA:
        return _CERO
    if medio in _HAY_QUE_VER_LA_PLATA and not vi_la_plata:
        return _CERO
    return total - quedo_debiendo


def fecha_de_cobro(medio: MedioPago, venta: date, dias_contraentrega: int) -> date:
    """Para cuándo se espera la plata si no se dice otra cosa: en contraentrega la entrega la
    transportadora unos días después; lo demás, el mismo día."""
    if dias_contraentrega < 0:
        raise ValorInvalidoError("Los días de cobro no pueden ser negativos")
    espera = dias_contraentrega if medio is MedioPago.CONTRAENTREGA else 0
    return venta + timedelta(days=espera)


@dataclass(frozen=True, slots=True)
class ParteDeVenta:
    """Lo que le toca a una chaqueta de una venta."""

    precio: Pesos
    domicilio_cobrado: Pesos
    cobrado: Pesos

    @property
    def quedo_debiendo(self) -> Pesos:
        return self.precio + self.domicilio_cobrado - self.cobrado


def repartir_venta(
    precio: Pesos,
    vigentes: Sequence[Pesos],
    *,
    cobrado: Pesos,
    domicilio_cobrado: Pesos = _CERO,
) -> list[ParteDeVenta]:
    """Una sola venta de una o varias chaquetas: todo se reparte según sus precios vigentes, con
    sumas exactas y sin que a ninguna se le cobre más de lo que vale su parte."""
    if not vigentes or any(v.valor <= 0 for v in vigentes):
        raise ValorInvalidoError("Falta el precio vigente de alguna chaqueta")
    total = precio + domicilio_cobrado
    if precio.valor <= 0 or not 0 <= cobrado.valor <= total.valor:
        raise ValorInvalidoError("El precio y lo cobrado no tienen sentido")
    if domicilio_cobrado.valor < 0:
        raise ValorInvalidoError("El domicilio no puede ser negativo")
    bases = [v.valor for v in vigentes]
    precios = repartir(precio.valor, bases)
    if any(p == 0 for p in precios):
        raise ValorInvalidoError("El precio no alcanza para repartirlo entre esas chaquetas")
    domicilios = repartir(domicilio_cobrado.valor, bases)
    totales = [p + d for p, d in zip(precios, domicilios, strict=True)]
    deudas = repartir((total - cobrado).valor, totales)
    return [
        ParteDeVenta(Pesos(p), Pesos(d), Pesos(t - debe))
        for p, d, t, debe in zip(precios, domicilios, totales, deudas, strict=True)
    ]
