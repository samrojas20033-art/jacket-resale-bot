"""Asientos por evento (la tabla de la sección 5). Cada función devuelve un asiento que cuadra.

Los montos son `Pesos` enteros. Las líneas con monto cero se omiten; si no queda nada que
registrar, el asiento se rechaza. Quien llama aporta el identificador único (para que un doble
clic no registre dos veces) y el momento (UTC con zona; la contabilidad usa la fecha de Bogotá).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from nucleo.contabilidad import Asiento, Cuenta, Linea, credito, debito
from nucleo.dinero import Pesos, ValorInvalidoError

CERO = Pesos(0)

# Dónde puede estar una chaqueta cuando se ajusta su costo.
_CUENTAS_DE_AJUSTE = frozenset(
    {Cuenta.MERCANCIA_EN_CAMINO, Cuenta.INVENTARIO, Cuenta.COSTO_DE_VENTAS, Cuenta.PERDIDAS}
)
_CUENTAS_DE_ORIGEN = frozenset(
    {Cuenta.MERCANCIA_EN_CAMINO, Cuenta.INVENTARIO, Cuenta.COSTO_DE_VENTAS}
)


def _asiento(
    identificador: str, momento: datetime, concepto: str, lineas: Iterable[Linea]
) -> Asiento:
    return Asiento(identificador, momento, concepto, tuple(x for x in lineas if x.monto.valor != 0))


def _no_negativo(monto: Pesos, nombre: str) -> None:
    if monto.valor < 0:
        raise ValorInvalidoError(f"{nombre} no puede ser negativo")


def _elegir(cuenta: Cuenta, permitidas: frozenset[Cuenta], nombre: str) -> None:
    if cuenta not in permitidas:
        raise ValorInvalidoError(f"{nombre}: la cuenta {cuenta.value!r} no es válida aquí")


def saldos_iniciales(
    identificador: str,
    momento: datetime,
    *,
    caja: Pesos,
    mercancia_en_camino: Pesos,
    inventario: Pesos,
    envios_por_pagar: Pesos,
    aportes: Pesos,
) -> Asiento:
    """Débito: caja, mercancía en camino (con su envío estimado) e inventario (al costo).
    Crédito: aportes y envíos por pagar. La diferencia va a utilidades anteriores."""
    for monto, nombre in (
        (caja, "La caja"),
        (mercancia_en_camino, "La mercancía en camino"),
        (inventario, "El inventario"),
        (envios_por_pagar, "Los envíos por pagar"),
        (aportes, "Los aportes"),
    ):
        _no_negativo(monto, nombre)
    diferencia = (caja + mercancia_en_camino + inventario) - (aportes + envios_por_pagar)
    lineas = [
        debito(Cuenta.CAJA, caja),
        debito(Cuenta.MERCANCIA_EN_CAMINO, mercancia_en_camino),
        debito(Cuenta.INVENTARIO, inventario),
        credito(Cuenta.APORTES, aportes),
        credito(Cuenta.ENVIOS_POR_PAGAR, envios_por_pagar),
    ]
    if diferencia.valor > 0:
        lineas.append(credito(Cuenta.UTILIDADES_ANTERIORES, diferencia))
    elif diferencia.valor < 0:
        lineas.append(debito(Cuenta.UTILIDADES_ANTERIORES, -diferencia))
    return _asiento(identificador, momento, "Saldos iniciales", lineas)


def aporte(identificador: str, momento: datetime, monto: Pesos) -> Asiento:
    return _asiento(
        identificador,
        momento,
        "Aporte",
        [debito(Cuenta.CAJA, monto), credito(Cuenta.APORTES, monto)],
    )


def retiro(identificador: str, momento: datetime, monto: Pesos) -> Asiento:
    return _asiento(
        identificador,
        momento,
        "Retiro",
        [debito(Cuenta.RETIROS, monto), credito(Cuenta.CAJA, monto)],
    )


def compra(
    identificador: str, momento: datetime, *, cobrado: Pesos, envio_estimado: Pesos
) -> Asiento:
    """ "La compré": mercancía en camino por lo cobrado (o su estimado) y el envío estimado."""
    _no_negativo(cobrado, "Lo cobrado")
    _no_negativo(envio_estimado, "El envío estimado")
    return _asiento(
        identificador,
        momento,
        "Compra de una chaqueta",
        [
            debito(Cuenta.MERCANCIA_EN_CAMINO, cobrado + envio_estimado),
            credito(Cuenta.CAJA, cobrado),
            credito(Cuenta.ENVIOS_POR_PAGAR, envio_estimado),
        ],
    )


def confirmar_valor_cobrado(
    identificador: str, momento: datetime, *, diferencia: Pesos, donde: Cuenta
) -> Asiento:
    """Lo que realmente me cobraron menos lo estimado. Positivo: me cobraron más."""
    _elegir(donde, _CUENTAS_DE_AJUSTE, "Confirmar lo cobrado")
    if diferencia.valor == 0:
        raise ValorInvalidoError("No hay diferencia que registrar")
    if diferencia.valor > 0:
        lineas = [debito(donde, diferencia), credito(Cuenta.CAJA, diferencia)]
    else:
        lineas = [debito(Cuenta.CAJA, -diferencia), credito(donde, -diferencia)]
    return _asiento(identificador, momento, "Valor cobrado confirmado", lineas)


@dataclass(frozen=True, slots=True)
class ParteEnvio:
    """Una chaqueta de un grupo: su envío estimado, su parte del envío pagado y dónde está."""

    estimado: Pesos
    pagado: Pesos
    donde: Cuenta


def pago_envio_grupo(
    identificador: str, momento: datetime, partes: Sequence[ParteEnvio]
) -> Asiento:
    """Débito: envíos por pagar (los estimados). Crédito: caja (lo pagado). La diferencia de cada
    chaqueta ajusta su costo en la misma cuenta que "Confirmo lo que me cobraron"."""
    if not partes:
        raise ValorInvalidoError("El pago del envío necesita al menos una chaqueta")
    for parte in partes:
        _elegir(parte.donde, _CUENTAS_DE_AJUSTE, "Pago del envío")
        _no_negativo(parte.estimado, "El envío estimado")
        _no_negativo(parte.pagado, "El envío pagado")
    estimado = Pesos(sum(x.estimado.valor for x in partes))
    pagado = Pesos(sum(x.pagado.valor for x in partes))
    lineas = [debito(Cuenta.ENVIOS_POR_PAGAR, estimado), credito(Cuenta.CAJA, pagado)]
    for parte in partes:
        diferencia = parte.pagado - parte.estimado
        if diferencia.valor > 0:
            lineas.append(debito(parte.donde, diferencia))
        elif diferencia.valor < 0:
            lineas.append(credito(parte.donde, -diferencia))
    return _asiento(identificador, momento, "Pago del envío del casillero", lineas)


def anular_envio_estimado(identificador: str, momento: datetime, monto: Pesos) -> Asiento:
    """Si la chaqueta no alcanzó a viajar, se anula el envío que se esperaba pagar."""
    return _asiento(
        identificador,
        momento,
        "Envío estimado anulado",
        [debito(Cuenta.ENVIOS_POR_PAGAR, monto), credito(Cuenta.MERCANCIA_EN_CAMINO, monto)],
    )


def llegada_a_bogota(identificador: str, momento: datetime, costo: Pesos) -> Asiento:
    return _asiento(
        identificador,
        momento,
        "Llegó a Bogotá",
        [debito(Cuenta.INVENTARIO, costo), credito(Cuenta.MERCANCIA_EN_CAMINO, costo)],
    )


def preparacion(identificador: str, momento: datetime, monto: Pesos) -> Asiento:
    """Limpieza, re-encerado u otros costos de dejarla lista para vender."""
    return _asiento(
        identificador,
        momento,
        "Preparación",
        [debito(Cuenta.INVENTARIO, monto), credito(Cuenta.CAJA, monto)],
    )


def venta(
    identificador: str,
    momento: datetime,
    *,
    precio: Pesos,
    cobrado: Pesos,
    costo_chaqueta: Pesos,
    domicilio_cobrado: Pesos = CERO,
    costos_de_venta: Pesos = CERO,
) -> Asiento:
    """Caja por lo cobrado y saldos por cobrar por lo que quedó debiendo; ventas por el precio y
    otros ingresos por el domicilio cobrado; costo de ventas contra inventario; y los costos de
    venta (lo que pagué para vender) contra caja."""
    for monto, nombre in (
        (cobrado, "Lo cobrado"),
        (costo_chaqueta, "El costo de la chaqueta"),
        (domicilio_cobrado, "El domicilio cobrado"),
        (costos_de_venta, "Los costos de venta"),
    ):
        _no_negativo(monto, nombre)
    total = precio + domicilio_cobrado
    if precio.valor <= 0:
        raise ValorInvalidoError("El precio de venta debe ser mayor que cero")
    if cobrado > total:
        raise ValorInvalidoError("No se puede cobrar más de lo vendido")
    return _asiento(
        identificador,
        momento,
        "Venta",
        [
            debito(Cuenta.CAJA, cobrado),
            debito(Cuenta.SALDOS_POR_COBRAR, total - cobrado),
            debito(Cuenta.COSTO_DE_VENTAS, costo_chaqueta),
            debito(Cuenta.COSTOS_DE_VENTA, costos_de_venta),
            credito(Cuenta.VENTAS, precio),
            credito(Cuenta.OTROS_INGRESOS, domicilio_cobrado),
            credito(Cuenta.INVENTARIO, costo_chaqueta),
            credito(Cuenta.CAJA, costos_de_venta),
        ],
    )


def cobro_saldo(identificador: str, momento: datetime, monto: Pesos) -> Asiento:
    return _asiento(
        identificador,
        momento,
        "Cobro de un saldo",
        [debito(Cuenta.CAJA, monto), credito(Cuenta.SALDOS_POR_COBRAR, monto)],
    )


def anticipo_encargo(identificador: str, momento: datetime, monto: Pesos) -> Asiento:
    return _asiento(
        identificador,
        momento,
        "Anticipo de un encargo",
        [debito(Cuenta.CAJA, monto), credito(Cuenta.ANTICIPOS_DE_CLIENTES, monto)],
    )


def entrega_encargo(
    identificador: str,
    momento: datetime,
    *,
    precio_acordado: Pesos,
    anticipo: Pesos,
    cobrado: Pesos,
    costo_chaqueta: Pesos,
    domicilio_cobrado: Pesos = CERO,
    costos_de_venta: Pesos = CERO,
) -> Asiento:
    """Como una venta, pero el anticipo ya recibido sale de "Anticipos de clientes"."""
    for monto, nombre in (
        (anticipo, "El anticipo"),
        (cobrado, "Lo cobrado"),
        (costo_chaqueta, "El costo de la chaqueta"),
        (domicilio_cobrado, "El domicilio cobrado"),
        (costos_de_venta, "Los costos de venta"),
    ):
        _no_negativo(monto, nombre)
    if precio_acordado.valor <= 0:
        raise ValorInvalidoError("El precio acordado debe ser mayor que cero")
    total = precio_acordado + domicilio_cobrado
    saldo = total - anticipo - cobrado
    if saldo.valor < 0:
        raise ValorInvalidoError("El anticipo y lo cobrado no pueden pasar del total de la entrega")
    return _asiento(
        identificador,
        momento,
        "Entrega de un encargo",
        [
            debito(Cuenta.ANTICIPOS_DE_CLIENTES, anticipo),
            debito(Cuenta.CAJA, cobrado),
            debito(Cuenta.SALDOS_POR_COBRAR, saldo),
            debito(Cuenta.COSTO_DE_VENTAS, costo_chaqueta),
            debito(Cuenta.COSTOS_DE_VENTA, costos_de_venta),
            credito(Cuenta.VENTAS, precio_acordado),
            credito(Cuenta.OTROS_INGRESOS, domicilio_cobrado),
            credito(Cuenta.INVENTARIO, costo_chaqueta),
            credito(Cuenta.CAJA, costos_de_venta),
        ],
    )


def encargo_cancelado(
    identificador: str, momento: datetime, *, anticipo: Pesos, devuelto: Pesos
) -> Asiento:
    """Lo devuelto sale de caja; lo que retengo del anticipo es otro ingreso."""
    _no_negativo(devuelto, "Lo devuelto")
    if devuelto > anticipo:
        raise ValorInvalidoError("No se puede devolver más que el anticipo")
    return _asiento(
        identificador,
        momento,
        "Encargo cancelado",
        [
            debito(Cuenta.ANTICIPOS_DE_CLIENTES, anticipo),
            credito(Cuenta.CAJA, devuelto),
            credito(Cuenta.OTROS_INGRESOS, anticipo - devuelto),
        ],
    )


def gasto(
    identificador: str, momento: datetime, monto: Pesos, *, financiero: bool = False
) -> Asiento:
    """Gasto operativo, o gasto financiero (intereses y comisiones de la tarjeta)."""
    cuenta = Cuenta.GASTOS_FINANCIEROS if financiero else Cuenta.GASTOS_OPERATIVOS
    return _asiento(
        identificador, momento, "Gasto", [debito(cuenta, monto), credito(Cuenta.CAJA, monto)]
    )


def reembolso_recibido(
    identificador: str, momento: datetime, *, monto: Pesos, donde: Cuenta
) -> Asiento:
    """Llegó un reembolso pendiente: entra a la caja y baja el costo (o la pérdida)."""
    _elegir(donde, _CUENTAS_DE_AJUSTE, "Reembolso recibido")
    return _asiento(
        identificador,
        momento,
        "Reembolso recibido",
        [debito(Cuenta.CAJA, monto), credito(donde, monto)],
    )


def problema_con_reembolso(
    identificador: str, momento: datetime, *, costo: Pesos, reembolsado: Pesos, origen: Cuenta
) -> Asiento:
    """La chaqueta sale: entra lo reembolsado y lo que no se recupera es pérdida."""
    _elegir(origen, _CUENTAS_DE_ORIGEN, "Problema con reembolso")
    _no_negativo(reembolsado, "Lo reembolsado")
    if reembolsado > costo:
        raise ValorInvalidoError("Lo reembolsado no puede pasar del costo de la chaqueta")
    return _asiento(
        identificador,
        momento,
        "Problema con reembolso",
        [
            debito(Cuenta.CAJA, reembolsado),
            debito(Cuenta.PERDIDAS, costo - reembolsado),
            credito(origen, costo),
        ],
    )


def problema_ajustado(
    identificador: str, momento: datetime, *, reembolsado: Pesos, origen: Cuenta
) -> Asiento:
    """Me quedo con la chaqueta y me reembolsan una parte: baja su costo."""
    _elegir(origen, _CUENTAS_DE_ORIGEN, "Problema ajustado")
    return _asiento(
        identificador,
        momento,
        "Problema ajustado",
        [debito(Cuenta.CAJA, reembolsado), credito(origen, reembolsado)],
    )


def devolucion_cliente(
    identificador: str,
    momento: datetime,
    *,
    devuelto: Pesos,
    saldo_anulado: Pesos,
    costo_chaqueta: Pesos,
) -> Asiento:
    """El cliente la devuelve: se devuelve lo cobrado, se anula el saldo y la chaqueta vuelve al
    inventario por su costo."""
    for monto, nombre in (
        (devuelto, "Lo devuelto"),
        (saldo_anulado, "El saldo anulado"),
        (costo_chaqueta, "El costo de la chaqueta"),
    ):
        _no_negativo(monto, nombre)
    return _asiento(
        identificador,
        momento,
        "Devolución de un cliente",
        [
            debito(Cuenta.DEVOLUCIONES, devuelto + saldo_anulado),
            debito(Cuenta.INVENTARIO, costo_chaqueta),
            credito(Cuenta.CAJA, devuelto),
            credito(Cuenta.SALDOS_POR_COBRAR, saldo_anulado),
            credito(Cuenta.COSTO_DE_VENTAS, costo_chaqueta),
        ],
    )
