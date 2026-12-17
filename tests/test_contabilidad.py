"""Libro contable de partida doble: asientos, saldos, anulaciones, cuadre y "mi inversión"."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

import pytest

from nucleo.contabilidad import (
    Asiento,
    AsientoDuplicadoError,
    AsientoInvalidoError,
    Cuenta,
    Libro,
    credito,
    debito,
    ganancia_total,
    rentabilidad_total,
)
from nucleo.dinero import Pesos, ValorInvalidoError
from nucleo.fechas import BOGOTA, Mes

MOMENTO = datetime(2026, 11, 15, 15, 0, tzinfo=UTC)


def asiento(identificador: str, monto: int, momento: datetime = MOMENTO) -> Asiento:
    """Aporte sencillo: caja contra aportes."""
    return Asiento(
        identificador,
        momento,
        "Aporte",
        (debito(Cuenta.CAJA, Pesos(monto)), credito(Cuenta.APORTES, Pesos(monto))),
    )


# --- Asientos ------------------------------------------------------------------------------


def test_asiento_que_no_cuadra_se_rechaza() -> None:
    with pytest.raises(AsientoInvalidoError, match="cuadra"):
        Asiento(
            "a1",
            MOMENTO,
            "Mal",
            (debito(Cuenta.CAJA, Pesos(100)), credito(Cuenta.APORTES, Pesos(99))),
        )


def test_asiento_necesita_dos_lineas_y_montos_positivos() -> None:
    with pytest.raises(AsientoInvalidoError):
        Asiento("a1", MOMENTO, "Solo una", (debito(Cuenta.CAJA, Pesos(100)),))
    with pytest.raises(AsientoInvalidoError):
        Asiento(
            "a1",
            MOMENTO,
            "Cero",
            (debito(Cuenta.CAJA, Pesos(0)), credito(Cuenta.APORTES, Pesos(0))),
        )
    with pytest.raises(AsientoInvalidoError):
        Asiento(
            "a1",
            MOMENTO,
            "Negativo",
            (debito(Cuenta.CAJA, Pesos(-5)), credito(Cuenta.APORTES, Pesos(-5))),
        )


def test_asiento_exige_identificador_y_fecha_con_zona() -> None:
    with pytest.raises(AsientoInvalidoError):
        asiento("  ", 100)
    with pytest.raises(ValueError, match="zona horaria"):
        asiento("a1", 100, datetime(2026, 11, 15, 15, 0))  # noqa: DTZ001


def test_asiento_guarda_utc_y_calcula_la_fecha_de_bogota() -> None:
    # 01:00 UTC del 1 de diciembre = 20:00 del 30 de noviembre en Bogotá.
    a = asiento("a1", 100, datetime(2026, 12, 1, 1, 0, tzinfo=UTC))
    assert a.fecha_bogota == date(2026, 11, 30)
    assert a.total == Pesos(100)
    # Una hora con otra zona se guarda en UTC.
    b = asiento("a2", 100, datetime(2026, 11, 30, 20, 0, tzinfo=BOGOTA))
    assert b.momento == datetime(2026, 12, 1, 1, 0, tzinfo=UTC)


def test_asiento_acepta_lista_de_lineas_y_la_guarda_como_tupla() -> None:
    a = Asiento(
        "a1",
        MOMENTO,
        "Aporte",
        [debito(Cuenta.CAJA, Pesos(10)), credito(Cuenta.APORTES, Pesos(10))],  # type: ignore[arg-type]
    )
    assert isinstance(a.lineas, tuple)


# --- Libro: saldos -------------------------------------------------------------------------


def test_saldos_con_su_naturaleza() -> None:
    libro = Libro().registrar(asiento("a1", 1000))
    assert libro.saldo(Cuenta.CAJA) == Pesos(1000)
    assert libro.saldo(Cuenta.APORTES) == Pesos(1000)
    assert libro.saldo(Cuenta.VENTAS) == Pesos(0)


def test_cuenta_deudora_y_acreedora_con_movimientos_en_contra() -> None:
    libro = Libro().registrar(asiento("a1", 1000))
    retiro = Asiento(
        "r1",
        MOMENTO,
        "Retiro",
        (debito(Cuenta.RETIROS, Pesos(300)), credito(Cuenta.CAJA, Pesos(300))),
    )
    libro = libro.registrar(retiro)
    assert libro.saldo(Cuenta.RETIROS) == Pesos(300)  # deudora: sube con débitos
    assert libro.saldo(Cuenta.CAJA) == Pesos(700)


def test_identificador_repetido_se_rechaza() -> None:
    libro = Libro().registrar(asiento("a1", 1000))
    assert libro.contiene("a1")
    with pytest.raises(AsientoDuplicadoError):
        libro.registrar(asiento("a1", 1000))
    assert len(libro.asientos) == 1


def test_el_libro_no_se_modifica_al_registrar() -> None:
    vacio = Libro()
    lleno = vacio.registrar(asiento("a1", 1000))
    assert vacio.asientos == ()
    assert len(lleno.asientos) == 1


def test_saldo_por_fecha_de_bogota() -> None:
    noviembre = asiento("n", 100, datetime(2026, 12, 1, 1, 0, tzinfo=UTC))  # 30 nov, Bogotá
    diciembre = asiento("d", 200, datetime(2026, 12, 1, 5, 0, tzinfo=UTC))  # 1 dic, Bogotá 00:00
    libro = Libro().registrar(noviembre).registrar(diciembre)
    assert libro.saldo(Cuenta.CAJA, hasta=date(2026, 11, 30)) == Pesos(100)
    assert libro.saldo(Cuenta.CAJA, desde=date(2026, 12, 1)) == Pesos(200)
    assert libro.saldo(Cuenta.CAJA, desde=date(2026, 11, 1), hasta=date(2026, 11, 30)) == Pesos(100)
    assert libro.saldo(Cuenta.CAJA) == Pesos(300)


# --- Anulaciones ("Corregir") --------------------------------------------------------------


def test_anular_deja_los_saldos_como_estaban_y_conserva_ambos_asientos() -> None:
    base = Libro().registrar(asiento("a1", 1000))
    con_error = base.registrar(asiento("a2", 250))
    corregido = con_error.anular("a2", "a2-anula", MOMENTO, "Me equivoqué de monto")
    assert corregido.saldo(Cuenta.CAJA) == base.saldo(Cuenta.CAJA)
    assert corregido.saldo(Cuenta.APORTES) == base.saldo(Cuenta.APORTES)
    assert len(corregido.asientos) == 3  # nada se borra
    assert corregido.anulado("a2")
    assert not corregido.anulado("a1")
    anulacion = corregido.asientos[-1]
    assert anulacion.anula_a == "a2"
    assert anulacion.motivo == "Me equivoqué de monto"


def test_anular_exige_motivo_y_un_registro_existente() -> None:
    libro = Libro().registrar(asiento("a1", 1000))
    with pytest.raises(ValorInvalidoError):
        libro.anular("a1", "x", MOMENTO, "   ")
    with pytest.raises(ValorInvalidoError):
        libro.anular("no-existe", "x", MOMENTO, "motivo")


def test_no_se_anula_dos_veces_ni_se_anula_una_anulacion() -> None:
    libro = Libro().registrar(asiento("a1", 1000)).anular("a1", "x1", MOMENTO, "motivo")
    with pytest.raises(ValorInvalidoError):
        libro.anular("a1", "x2", MOMENTO, "otra vez")
    with pytest.raises(ValorInvalidoError):
        libro.anular("x1", "x3", MOMENTO, "anular la anulación")


def test_registrar_no_acepta_anulaciones_hechas_a_mano() -> None:
    libro = Libro().registrar(asiento("a1", 1000))
    falso = Asiento(
        "x",
        MOMENTO,
        "Falsa anulación",
        (debito(Cuenta.APORTES, Pesos(1000)), credito(Cuenta.CAJA, Pesos(1000))),
        anula_a="a1",
        motivo="a mano",
    )
    with pytest.raises(AsientoInvalidoError):
        libro.registrar(falso)


def test_la_anulacion_de_un_mes_cerrado_usa_su_propia_fecha() -> None:
    nueva = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
    base = Libro().registrar(asiento("a1", 1000))
    libro = replace(base, cerrado_hasta=Mes(2026, 11)).anular("a1", "x", nueva, "motivo")
    # En noviembre queda el aporte; la corrección cae en el mes abierto (diciembre).
    assert libro.saldo(Cuenta.CAJA, hasta=date(2026, 11, 30)) == Pesos(1000)
    assert libro.saldo(Cuenta.CAJA, hasta=date(2026, 12, 31)) == Pesos(0)


# --- Balance, utilidad y cuadre ------------------------------------------------------------


def test_balance_y_cuadre_con_ventas_y_gastos() -> None:
    libro = (
        Libro()
        .registrar(asiento("a1", 1000))
        .registrar(
            Asiento(
                "v",
                MOMENTO,
                "Venta",
                (
                    debito(Cuenta.CAJA, Pesos(600)),
                    credito(Cuenta.VENTAS, Pesos(600)),
                ),
            )
        )
        .registrar(
            Asiento(
                "g",
                MOMENTO,
                "Gasto",
                (
                    debito(Cuenta.GASTOS_OPERATIVOS, Pesos(150)),
                    credito(Cuenta.CAJA, Pesos(150)),
                ),
            )
        )
    )
    assert libro.utilidad_neta() == Pesos(450)
    assert libro.activos() == Pesos(1450)
    assert libro.pasivos() == Pesos(0)
    assert libro.patrimonio() == Pesos(1450)
    control = libro.control_de_cuadre()
    assert control.cuadra
    assert control.patrimonio == control.esperado == Pesos(1450)
    assert control.diferencia == Pesos(0)


def test_utilidad_neta_resta_devoluciones_costos_gastos_y_perdidas() -> None:
    cuentas_debito = [
        Cuenta.DEVOLUCIONES,
        Cuenta.COSTO_DE_VENTAS,
        Cuenta.COSTOS_DE_VENTA,
        Cuenta.GASTOS_OPERATIVOS,
        Cuenta.GASTOS_FINANCIEROS,
        Cuenta.PERDIDAS,
    ]
    libro = Libro().registrar(asiento("a", 10000))
    libro = libro.registrar(
        Asiento(
            "ing",
            MOMENTO,
            "Ingresos",
            (
                debito(Cuenta.CAJA, Pesos(1500)),
                credito(Cuenta.VENTAS, Pesos(1000)),
                credito(Cuenta.OTROS_INGRESOS, Pesos(500)),
            ),
        )
    )
    for i, cuenta in enumerate(cuentas_debito):
        libro = libro.registrar(
            Asiento(
                f"e{i}",
                MOMENTO,
                "Egreso",
                (debito(cuenta, Pesos(100)), credito(Cuenta.CAJA, Pesos(100))),
            )
        )
    assert libro.utilidad_neta() == Pesos(1500 - 600)
    assert libro.control_de_cuadre().cuadra


def test_utilidad_neta_por_periodo_usa_la_fecha_de_bogota() -> None:
    venta_noviembre = Asiento(
        "v1",
        datetime(2026, 12, 1, 1, 0, tzinfo=UTC),  # 30 nov 20:00, Bogotá
        "Venta",
        (debito(Cuenta.CAJA, Pesos(500)), credito(Cuenta.VENTAS, Pesos(500))),
    )
    venta_diciembre = Asiento(
        "v2",
        datetime(2026, 12, 1, 5, 0, tzinfo=UTC),
        "Venta",
        (debito(Cuenta.CAJA, Pesos(300)), credito(Cuenta.VENTAS, Pesos(300))),
    )
    libro = Libro().registrar(venta_noviembre).registrar(venta_diciembre)
    assert libro.utilidad_neta(desde=date(2026, 11, 1), hasta=date(2026, 11, 30)) == Pesos(500)
    assert libro.utilidad_neta(desde=date(2026, 12, 1), hasta=date(2026, 12, 31)) == Pesos(300)


# --- Prueba 33: mi inversión ---------------------------------------------------------------


def test_33_mi_inversion() -> None:
    ganancia = ganancia_total(
        patrimonio=Pesos(5900000), retiros=Pesos(0), aportes_totales=Pesos(5000000)
    )
    assert ganancia == Pesos(900000)
    rentabilidad = rentabilidad_total(ganancia, Pesos(5000000))
    assert rentabilidad.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP) == Decimal("0.180")


def test_ganancia_total_suma_lo_retirado() -> None:
    # Retiré $1.000.000 y el negocio vale $5.500.000 con $5.000.000 aportados → ganancia $1.500.000.
    assert ganancia_total(Pesos(5500000), Pesos(1000000), Pesos(5000000)) == Pesos(1500000)


def test_rentabilidad_sin_aportes_se_rechaza() -> None:
    with pytest.raises(ValorInvalidoError):
        rentabilidad_total(Pesos(100), Pesos(0))


def test_mi_inversion_desde_el_libro() -> None:
    libro = Libro().registrar(asiento("a1", 5000000))
    libro = libro.registrar(
        Asiento(
            "v",
            MOMENTO,
            "Utilidad",
            (debito(Cuenta.CAJA, Pesos(900000)), credito(Cuenta.VENTAS, Pesos(900000))),
        )
    )
    inversion = libro.mi_inversion()
    assert inversion.aportes_totales == Pesos(5000000)
    assert inversion.retiros == Pesos(0)
    assert inversion.patrimonio == Pesos(5900000)
    assert inversion.ganancia_total == Pesos(900000)
    assert inversion.rentabilidad_total is not None
    assert inversion.rentabilidad_total.quantize(Decimal("0.001")) == Decimal("0.180")


def test_mi_inversion_sin_aportes_no_tiene_rentabilidad() -> None:
    assert Libro().mi_inversion().rentabilidad_total is None
