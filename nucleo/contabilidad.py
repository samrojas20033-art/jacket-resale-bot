"""Libro contable de partida doble (puro: sin base de datos ni internet).

- Cada asiento cuadra (débitos = créditos) antes de existir.
- Nada se borra: un error se corrige con una anulación (`Libro.anular`), que es otro asiento.
- Un mes cerrado (y todo lo anterior) no admite asientos; corregir algo de un mes cerrado queda
  en el mes abierto, y lo de un mes abierto, en su mismo mes.
- Fechas: se guardan en UTC y la contabilidad usa la fecha de Bogotá.
- `patrimonio = activos − pasivos` y debe ser igual a
  `aportes_totales − retiros + utilidades_anteriores + utilidad_neta_acumulada`.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from nucleo.capital import capital_de_trabajo
from nucleo.dinero import Pesos, ValorInvalidoError
from nucleo.fechas import Mes, a_utc, fecha_bogota
from nucleo.formato import formato_mes, formato_pesos


class AsientoInvalidoError(ValorInvalidoError):
    """Un asiento no cuadra o está mal armado."""


class AsientoDuplicadoError(ValorInvalidoError):
    """Ya existe un asiento con ese identificador (por ejemplo, un doble clic)."""


class MesCerradoError(ValorInvalidoError):
    """Se intentó registrar algo con fecha de un mes ya cerrado."""


def exigir_mes_abierto(dia: date, cerrado_hasta: Mes | None) -> None:
    if cerrado_hasta is not None and Mes.de(dia) <= cerrado_hasta:
        mes = formato_mes(dia)
        raise MesCerradoError(
            f"El mes de {mes} ya está cerrado: ponle una fecha de un mes abierto o reábrelo "
            "con una nota"
        )


class Cuenta(StrEnum):
    CAJA = "caja"
    MERCANCIA_EN_CAMINO = "mercancia_en_camino"
    INVENTARIO = "inventario"
    SALDOS_POR_COBRAR = "saldos_por_cobrar"
    ENVIOS_POR_PAGAR = "envios_por_pagar"
    ANTICIPOS_DE_CLIENTES = "anticipos_de_clientes"
    APORTES = "aportes"
    RETIROS = "retiros"
    UTILIDADES_ANTERIORES = "utilidades_anteriores"
    VENTAS = "ventas"
    OTROS_INGRESOS = "otros_ingresos"
    DEVOLUCIONES = "devoluciones"
    COSTO_DE_VENTAS = "costo_de_ventas"
    COSTOS_DE_VENTA = "costos_de_venta"
    GASTOS_OPERATIVOS = "gastos_operativos"
    GASTOS_FINANCIEROS = "gastos_financieros"
    PERDIDAS = "perdidas"


ACTIVOS = (
    Cuenta.CAJA,
    Cuenta.MERCANCIA_EN_CAMINO,
    Cuenta.INVENTARIO,
    Cuenta.SALDOS_POR_COBRAR,
)
PASIVOS = (Cuenta.ENVIOS_POR_PAGAR, Cuenta.ANTICIPOS_DE_CLIENTES)

# Cuentas que suben con un débito (el resto sube con un crédito).
_DEUDORAS = frozenset(
    {
        *ACTIVOS,
        Cuenta.RETIROS,
        Cuenta.DEVOLUCIONES,
        Cuenta.COSTO_DE_VENTAS,
        Cuenta.COSTOS_DE_VENTA,
        Cuenta.GASTOS_OPERATIVOS,
        Cuenta.GASTOS_FINANCIEROS,
        Cuenta.PERDIDAS,
    }
)

Lado = Literal["debito", "credito"]


@dataclass(frozen=True, slots=True)
class Linea:
    cuenta: Cuenta
    lado: Lado
    monto: Pesos


def debito(cuenta: Cuenta, monto: Pesos) -> Linea:
    return Linea(cuenta, "debito", monto)


def credito(cuenta: Cuenta, monto: Pesos) -> Linea:
    return Linea(cuenta, "credito", monto)


@dataclass(frozen=True, slots=True)
class Asiento:
    """Un movimiento que cuadra. `anula_a` y `motivo` solo los llena `Libro.anular`."""

    id: str
    momento: datetime
    concepto: str
    lineas: tuple[Linea, ...]
    anula_a: str | None = None
    motivo: str | None = None

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise AsientoInvalidoError("El asiento necesita un identificador")
        object.__setattr__(self, "momento", a_utc(self.momento))
        object.__setattr__(self, "lineas", tuple(self.lineas))
        if len(self.lineas) < 2:
            raise AsientoInvalidoError("Un asiento necesita al menos dos líneas")
        if any(linea.monto.valor <= 0 for linea in self.lineas):
            raise AsientoInvalidoError("Cada línea del asiento debe tener un monto mayor que cero")
        if self.total_debitos != self.total_creditos:
            raise AsientoInvalidoError(
                f"El asiento no cuadra: débitos {formato_pesos(self.total_debitos)} y "
                f"créditos {formato_pesos(self.total_creditos)}"
            )

    @property
    def total_debitos(self) -> Pesos:
        return Pesos(sum(x.monto.valor for x in self.lineas if x.lado == "debito"))

    @property
    def total_creditos(self) -> Pesos:
        return Pesos(sum(x.monto.valor for x in self.lineas if x.lado == "credito"))

    @property
    def total(self) -> Pesos:
        return self.total_debitos

    @property
    def fecha_bogota(self) -> date:
        return fecha_bogota(self.momento)


@dataclass(frozen=True, slots=True)
class ControlCuadre:
    patrimonio: Pesos
    esperado: Pesos
    diferencia: Pesos

    @property
    def cuadra(self) -> bool:
        return self.diferencia.valor == 0


@dataclass(frozen=True, slots=True)
class MiInversion:
    """Lo que he puesto, cuánto vale hoy el negocio y mi ganancia."""

    aportes_totales: Pesos
    retiros: Pesos
    patrimonio: Pesos
    ganancia_total: Pesos
    rentabilidad_total: Decimal | None


def ganancia_total(patrimonio: Pesos, retiros: Pesos, aportes_totales: Pesos) -> Pesos:
    """`ganancia_total = patrimonio + retiros − aportes_totales`."""
    return patrimonio + retiros - aportes_totales


def rentabilidad_total(ganancia: Pesos, aportes_totales: Pesos) -> Decimal:
    """`rentabilidad_total = ganancia_total ÷ aportes_totales` (fracción: 0,18 es 18 %)."""
    if aportes_totales.valor <= 0:
        raise ValorInvalidoError("Sin aportes no hay rentabilidad que calcular")
    return Decimal(ganancia.valor) / Decimal(aportes_totales.valor)


@dataclass(frozen=True, slots=True)
class Libro:
    """Todos los asientos, en orden. Es inmutable: registrar devuelve un libro nuevo."""

    asientos: tuple[Asiento, ...] = ()
    cerrado_hasta: Mes | None = None  # el último mes cerrado

    def contiene(self, identificador: str) -> bool:
        return any(a.id == identificador for a in self.asientos)

    def anulado(self, identificador: str) -> bool:
        return any(a.anula_a == identificador for a in self.asientos)

    def registrar(self, asiento: Asiento) -> Libro:
        if asiento.anula_a is not None:
            raise AsientoInvalidoError("Las anulaciones se registran solo con `anular`")
        return self._agregar(asiento)

    def _agregar(self, asiento: Asiento) -> Libro:
        if self.contiene(asiento.id):
            raise AsientoDuplicadoError(f"Ya existe el asiento {asiento.id!r}")
        exigir_mes_abierto(asiento.fecha_bogota, self.cerrado_hasta)
        return replace(self, asientos=(*self.asientos, asiento))

    def anular(self, identificador: str, nuevo_id: str, momento: datetime, motivo: str) -> Libro:
        """ "Corregir": agrega un asiento inverso con su motivo. No se borra nada."""
        if not motivo.strip():
            raise ValorInvalidoError("Anular un registro exige un motivo")
        original = next((a for a in self.asientos if a.id == identificador), None)
        if original is None:
            raise ValorInvalidoError(f"No existe el asiento {identificador!r}")
        if original.anula_a is not None:
            raise ValorInvalidoError("Una anulación no se puede anular")
        if self.anulado(identificador):
            raise ValorInvalidoError("Ese registro ya fue anulado")
        mes = Mes.de(original.fecha_bogota)
        abierto = self.cerrado_hasta is None or mes > self.cerrado_hasta
        if abierto and mes < Mes.de(fecha_bogota(momento)):
            momento = original.momento
        inverso = tuple(
            Linea(x.cuenta, "credito" if x.lado == "debito" else "debito", x.monto)
            for x in original.lineas
        )
        anulacion = Asiento(
            nuevo_id,
            momento,
            f"Anulación de {original.concepto}",
            inverso,
            anula_a=identificador,
            motivo=motivo.strip(),
        )
        return self._agregar(anulacion)

    def _en_periodo(self, desde: date | None, hasta: date | None) -> Iterable[Asiento]:
        for a in self.asientos:
            dia = a.fecha_bogota
            if (desde is None or dia >= desde) and (hasta is None or dia <= hasta):
                yield a

    def saldo(
        self, cuenta: Cuenta, *, desde: date | None = None, hasta: date | None = None
    ) -> Pesos:
        """Saldo con la naturaleza de la cuenta (positivo = lo normal en esa cuenta)."""
        total = 0
        for a in self._en_periodo(desde, hasta):
            for x in a.lineas:
                if x.cuenta is cuenta:
                    total += x.monto.valor if x.lado == "debito" else -x.monto.valor
        return Pesos(total if cuenta in _DEUDORAS else -total)

    def _suma(self, cuentas: Iterable[Cuenta], hasta: date | None) -> Pesos:
        return Pesos(sum(self.saldo(c, hasta=hasta).valor for c in cuentas))

    def activos(self, hasta: date | None = None) -> Pesos:
        return self._suma(ACTIVOS, hasta)

    def pasivos(self, hasta: date | None = None) -> Pesos:
        return self._suma(PASIVOS, hasta)

    def patrimonio(self, hasta: date | None = None) -> Pesos:
        return self.activos(hasta) - self.pasivos(hasta)

    def utilidad_neta(self, *, desde: date | None = None, hasta: date | None = None) -> Pesos:
        """`ventas + otros ingresos − devoluciones − costo de ventas − costos de venta −
        gastos operativos − gastos financieros − pérdidas`."""

        def s(cuenta: Cuenta) -> int:
            return self.saldo(cuenta, desde=desde, hasta=hasta).valor

        return Pesos(
            s(Cuenta.VENTAS)
            + s(Cuenta.OTROS_INGRESOS)
            - s(Cuenta.DEVOLUCIONES)
            - s(Cuenta.COSTO_DE_VENTAS)
            - s(Cuenta.COSTOS_DE_VENTA)
            - s(Cuenta.GASTOS_OPERATIVOS)
            - s(Cuenta.GASTOS_FINANCIEROS)
            - s(Cuenta.PERDIDAS)
        )

    def aportes_totales(self, hasta: date | None = None) -> Pesos:
        return self.saldo(Cuenta.APORTES, hasta=hasta)

    def retiros(self, hasta: date | None = None) -> Pesos:
        return self.saldo(Cuenta.RETIROS, hasta=hasta)

    def control_de_cuadre(self, hasta: date | None = None) -> ControlCuadre:
        """Compara el patrimonio (activos − pasivos) con la fórmula del capital de trabajo."""
        patrimonio = self.patrimonio(hasta)
        esperado = capital_de_trabajo(
            self.aportes_totales(hasta),
            self.retiros(hasta),
            self.saldo(Cuenta.UTILIDADES_ANTERIORES, hasta=hasta),
            self.utilidad_neta(hasta=hasta),
        )
        return ControlCuadre(patrimonio, esperado, patrimonio - esperado)

    def mi_inversion(self, hasta: date | None = None) -> MiInversion:
        aportes = self.aportes_totales(hasta)
        retiros = self.retiros(hasta)
        patrimonio = self.patrimonio(hasta)
        ganancia = ganancia_total(patrimonio, retiros, aportes)
        rentabilidad = rentabilidad_total(ganancia, aportes) if aportes.valor > 0 else None
        return MiInversion(aportes, retiros, patrimonio, ganancia, rentabilidad)
