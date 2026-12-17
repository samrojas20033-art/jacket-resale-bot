"""Reportes contables (puro): estado de resultados, balance, flujo de caja y gastos.

Todo sale del libro. Como ningún asiento se modifica y una corrección es otro asiento con su
propia fecha, lo de un periodo ya pasado no cambia al corregir después.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from nucleo.contabilidad import Asiento, Cuenta, Libro
from nucleo.dinero import Pesos, redondear_peso
from nucleo.fechas import Mes
from nucleo.proyeccion import rentabilidad_mensual

SIN_CATEGORIA = "Sin categoría"

_CUENTAS_DE_GASTO = (Cuenta.GASTOS_OPERATIVOS, Cuenta.GASTOS_FINANCIEROS)


@dataclass(frozen=True, slots=True)
class EstadoDeResultados:
    ventas: Pesos
    otros_ingresos: Pesos
    devoluciones: Pesos
    costo_de_ventas: Pesos
    costos_de_venta: Pesos
    gastos_operativos: Pesos
    gastos_financieros: Pesos
    perdidas: Pesos

    @property
    def ingresos_netos(self) -> Pesos:
        return self.ventas + self.otros_ingresos - self.devoluciones

    @property
    def utilidad_bruta(self) -> Pesos:
        return self.ingresos_netos - self.costo_de_ventas

    @property
    def utilidad_neta(self) -> Pesos:
        return (
            self.utilidad_bruta
            - self.costos_de_venta
            - self.gastos_operativos
            - self.gastos_financieros
            - self.perdidas
        )

    @property
    def margen_bruto(self) -> Decimal | None:
        """Utilidad bruta ÷ ingresos netos; `None` si no entró nada."""
        return self._sobre_ingresos(self.utilidad_bruta)

    @property
    def margen_neto(self) -> Decimal | None:
        return self._sobre_ingresos(self.utilidad_neta)

    @property
    def parte_en_gastos(self) -> Decimal | None:
        """Qué parte de la utilidad bruta se va en gastos; `None` si no hubo utilidad bruta."""
        return self._de_la_bruta(self.gastos_operativos + self.gastos_financieros)

    @property
    def parte_en_intereses(self) -> Decimal | None:
        return self._de_la_bruta(self.gastos_financieros)

    def _de_la_bruta(self, gasto: Pesos) -> Decimal | None:
        base = self.utilidad_bruta.valor
        return Decimal(gasto.valor) / Decimal(base) if base > 0 else None

    def _sobre_ingresos(self, utilidad: Pesos) -> Decimal | None:
        base = self.ingresos_netos.valor
        return Decimal(utilidad.valor) / Decimal(base) if base > 0 else None


@dataclass(frozen=True, slots=True)
class Balance:
    caja: Pesos
    mercancia_en_camino: Pesos
    inventario: Pesos
    saldos_por_cobrar: Pesos
    envios_por_pagar: Pesos
    anticipos_de_clientes: Pesos
    activos: Pesos
    pasivos: Pesos
    patrimonio: Pesos
    cuadra: bool
    diferencia: Pesos


@dataclass(frozen=True, slots=True)
class FlujoDelMes:
    mes: Mes
    saldo_inicial: Pesos
    entradas: Pesos
    salidas: Pesos
    saldo_final: Pesos


def estado_de_resultados(libro: Libro, desde: date, hasta: date) -> EstadoDeResultados:
    def s(cuenta: Cuenta) -> Pesos:
        return libro.saldo(cuenta, desde=desde, hasta=hasta)

    return EstadoDeResultados(
        ventas=s(Cuenta.VENTAS),
        otros_ingresos=s(Cuenta.OTROS_INGRESOS),
        devoluciones=s(Cuenta.DEVOLUCIONES),
        costo_de_ventas=s(Cuenta.COSTO_DE_VENTAS),
        costos_de_venta=s(Cuenta.COSTOS_DE_VENTA),
        gastos_operativos=s(Cuenta.GASTOS_OPERATIVOS),
        gastos_financieros=s(Cuenta.GASTOS_FINANCIEROS),
        perdidas=s(Cuenta.PERDIDAS),
    )


def reserva_para_impuestos(utilidad_neta: Pesos, reserva: Decimal) -> Pesos:
    """`reserva_% × utilidad_neta`, solo si es positiva. `reserva` es una fracción (0,10 = 10 %)."""
    if utilidad_neta.valor <= 0:
        return Pesos(0)
    return Pesos(redondear_peso(Decimal(utilidad_neta.valor) * reserva))


def balance(libro: Libro, hasta: date | None = None) -> Balance:
    def s(cuenta: Cuenta) -> Pesos:
        return libro.saldo(cuenta, hasta=hasta)

    control = libro.control_de_cuadre(hasta)
    return Balance(
        caja=s(Cuenta.CAJA),
        mercancia_en_camino=s(Cuenta.MERCANCIA_EN_CAMINO),
        inventario=s(Cuenta.INVENTARIO),
        saldos_por_cobrar=s(Cuenta.SALDOS_POR_COBRAR),
        envios_por_pagar=s(Cuenta.ENVIOS_POR_PAGAR),
        anticipos_de_clientes=s(Cuenta.ANTICIPOS_DE_CLIENTES),
        activos=libro.activos(hasta),
        pasivos=libro.pasivos(hasta),
        patrimonio=control.patrimonio,
        cuadra=control.cuadra,
        diferencia=control.diferencia,
    )


@dataclass(frozen=True, slots=True)
class CrecimientoDelMes:
    mes: Mes
    capital_inicial: Pesos  # el patrimonio al empezar el mes
    aportes: Pesos
    retiros: Pesos
    utilidad_neta: Pesos
    capital_final: Pesos

    @property
    def crecimiento(self) -> Pesos:
        return self.capital_final - self.capital_inicial

    @property
    def rentabilidad(self) -> Decimal | None:
        return rentabilidad_mensual(self.utilidad_neta, self.capital_inicial)


def crecimiento_por_mes(libro: Libro, desde: Mes, hasta: Mes) -> list[CrecimientoDelMes]:
    return [
        CrecimientoDelMes(
            mes,
            libro.patrimonio(mes.primer_dia - timedelta(days=1)),
            libro.saldo(Cuenta.APORTES, desde=mes.primer_dia, hasta=mes.ultimo_dia),
            libro.saldo(Cuenta.RETIROS, desde=mes.primer_dia, hasta=mes.ultimo_dia),
            libro.utilidad_neta(desde=mes.primer_dia, hasta=mes.ultimo_dia),
            libro.patrimonio(mes.ultimo_dia),
        )
        for mes in Mes.rango(desde, hasta)
    ]


@dataclass(frozen=True, slots=True)
class ParteDelNegocio:
    nombre: str
    monto: Pesos
    parte: Decimal | None  # fracción de todo lo que tiene el negocio


def partes_del_negocio(b: Balance) -> list[ParteDelNegocio]:
    """En qué está lo que tiene el negocio, antes de restar lo que debe. Con algo en negativo
    (o sin nada) los porcentajes no dicen nada y van en `None`."""
    montos = (
        ("En la caja", b.caja),
        ("En camino", b.mercancia_en_camino),
        ("En inventario", b.inventario),
        ("Por cobrar", b.saldos_por_cobrar),
    )
    total = sum(monto.valor for _, monto in montos)
    sirve = total > 0 and all(monto.valor >= 0 for _, monto in montos)
    return [
        ParteDelNegocio(nombre, monto, Decimal(monto.valor) / total if sirve else None)
        for nombre, monto in montos
    ]


def _anulados_en_su_mismo_mes(libro: Libro) -> frozenset[str]:
    """Los asientos y sus anulaciones que se hicieron en el mismo mes: como si no hubieran sido."""
    por_id = {a.id: a for a in libro.asientos}
    pares: set[str] = set()
    for a in libro.asientos:
        if a.anula_a is None:
            continue
        if Mes.de(por_id[a.anula_a].fecha_bogota) == Mes.de(a.fecha_bogota):
            pares.update((a.id, a.anula_a))
    return frozenset(pares)


def flujo_por_mes(libro: Libro, desde: Mes, hasta: Mes) -> list[FlujoDelMes]:
    """Lo que entró y salió de la caja cada mes.

    Lo corregido dentro del mismo mes no cuenta en ninguno de los dos lados; una corrección de
    un mes anterior se ve en el mes en que se hizo.
    """
    sin_efecto = _anulados_en_su_mismo_mes(libro)
    meses = Mes.rango(desde, hasta)
    entradas = dict.fromkeys(meses, 0)
    salidas = dict.fromkeys(meses, 0)
    for a in libro.asientos:
        mes = Mes.de(a.fecha_bogota)
        if mes not in entradas or a.id in sin_efecto:
            continue
        for linea in a.lineas:
            if linea.cuenta is Cuenta.CAJA:
                lado = entradas if linea.lado == "debito" else salidas
                lado[mes] += linea.monto.valor
    return [
        FlujoDelMes(
            mes,
            libro.saldo(Cuenta.CAJA, hasta=mes.primer_dia - timedelta(days=1)),
            Pesos(entradas[mes]),
            Pesos(salidas[mes]),
            libro.saldo(Cuenta.CAJA, hasta=mes.ultimo_dia),
        )
        for mes in meses
    ]


def _gasto_de(asiento: Asiento, cuentas: tuple[Cuenta, ...]) -> int:
    return sum(
        x.monto.valor if x.lado == "debito" else -x.monto.valor
        for x in asiento.lineas
        if x.cuenta in cuentas
    )


def gastos_por_categoria(
    libro: Libro,
    categorias: Mapping[str, str],
    desde: Mes,
    hasta: Mes,
    *,
    cuentas: tuple[Cuenta, ...] = _CUENTAS_DE_GASTO,
) -> dict[Mes, dict[str, Pesos]]:
    """Gastos de cada mes (operativos y financieros, o solo los de `cuentas`). `categorias`:
    identificador del asiento → categoría; una corrección resta en la categoría de lo que
    corrige."""
    totales: dict[Mes, dict[str, int]] = {mes: {} for mes in Mes.rango(desde, hasta)}
    for a in libro.asientos:
        del_mes = totales.get(Mes.de(a.fecha_bogota))
        monto = _gasto_de(a, cuentas)
        if del_mes is None or monto == 0:
            continue
        categoria = categorias.get(a.anula_a or a.id, SIN_CATEGORIA)
        del_mes[categoria] = del_mes.get(categoria, 0) + monto
    return {
        mes: {nombre: Pesos(v) for nombre, v in del_mes.items() if v != 0}
        for mes, del_mes in totales.items()
    }
