"""Asientos por evento (tabla de la sección 5) y pruebas 30, 37 (envío) y 43 (al azar)."""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from nucleo import asientos as ev
from nucleo.asientos import ParteEnvio
from nucleo.contabilidad import Asiento, Cuenta, Libro
from nucleo.dinero import Pesos, ValorInvalidoError, repartir

MOMENTO = datetime(2026, 11, 15, 15, 0, tzinfo=UTC)
CERO = Pesos(0)


def p(valor: int) -> Pesos:
    return Pesos(valor)


def saldos(libro: Libro) -> dict[Cuenta, int]:
    return {cuenta: libro.saldo(cuenta).valor for cuenta in Cuenta}


def con_aporte(monto: int = 5000000) -> Libro:
    return Libro().registrar(ev.aporte("aporte", MOMENTO, p(monto)))


# --- Prueba 30: un mes de ejemplo ----------------------------------------------------------


def test_30_un_mes_de_ejemplo() -> None:
    libro = con_aporte(5000000)
    # Compra confirmada: lo cobrado por USD 87,74 y el envío estimado de viajar sola.
    libro = libro.registrar(
        ev.compra("compra", MOMENTO, cobrado=p(298228), envio_estimado=p(50985))
    )
    assert libro.saldo(Cuenta.MERCANCIA_EN_CAMINO) == p(349213)
    assert libro.saldo(Cuenta.ENVIOS_POR_PAGAR) == p(50985)
    # Pago del envío del casillero, igual al estimado.
    libro = libro.registrar(
        ev.pago_envio_grupo(
            "envio", MOMENTO, [ParteEnvio(p(50985), p(50985), Cuenta.MERCANCIA_EN_CAMINO)]
        )
    )
    libro = libro.registrar(ev.llegada_a_bogota("llego", MOMENTO, p(349213)))
    # Venta en $640.000 con un domicilio que pagué de $15.000, y un gasto de publicidad.
    libro = libro.registrar(
        ev.venta(
            "venta",
            MOMENTO,
            precio=p(640000),
            cobrado=p(640000),
            costo_chaqueta=p(349213),
            costos_de_venta=p(15000),
        )
    )
    libro = libro.registrar(ev.gasto("publicidad", MOMENTO, p(50000)))

    assert libro.saldo(Cuenta.CAJA) == p(5225787)
    assert libro.utilidad_neta() == p(225787)
    assert libro.patrimonio() == p(5225787)
    assert libro.activos() == libro.pasivos() + libro.patrimonio()
    assert libro.control_de_cuadre().cuadra
    assert libro.saldo(Cuenta.INVENTARIO) == CERO
    assert libro.saldo(Cuenta.MERCANCIA_EN_CAMINO) == CERO
    assert libro.saldo(Cuenta.ENVIOS_POR_PAGAR) == CERO


# --- Saldos iniciales ----------------------------------------------------------------------


def test_saldos_iniciales_sin_chaquetas_ni_diferencia() -> None:
    # Respuestas del usuario: caja $2.000.000 y aporte total $2.000.000.
    libro = Libro().registrar(
        ev.saldos_iniciales(
            "ini",
            MOMENTO,
            caja=p(2000000),
            mercancia_en_camino=CERO,
            inventario=CERO,
            envios_por_pagar=CERO,
            aportes=p(2000000),
        )
    )
    assert libro.saldo(Cuenta.CAJA) == p(2000000)
    assert libro.saldo(Cuenta.UTILIDADES_ANTERIORES) == CERO
    assert libro.control_de_cuadre().cuadra


def test_saldos_iniciales_con_chaquetas_en_camino_y_envio_estimado() -> None:
    libro = Libro().registrar(
        ev.saldos_iniciales(
            "ini",
            MOMENTO,
            caja=p(1000000),
            mercancia_en_camino=p(349213),
            inventario=CERO,
            envios_por_pagar=p(50985),
            aportes=p(1298228),
        )
    )
    assert libro.saldo(Cuenta.UTILIDADES_ANTERIORES) == CERO
    assert libro.saldo(Cuenta.ENVIOS_POR_PAGAR) == p(50985)
    assert libro.control_de_cuadre().cuadra


def test_diferencia_positiva_va_a_utilidades_anteriores() -> None:
    libro = Libro().registrar(
        ev.saldos_iniciales(
            "ini",
            MOMENTO,
            caja=p(1000000),
            mercancia_en_camino=CERO,
            inventario=p(500000),
            envios_por_pagar=CERO,
            aportes=p(1200000),
        )
    )
    assert libro.saldo(Cuenta.UTILIDADES_ANTERIORES) == p(300000)
    assert libro.patrimonio() == p(1500000)
    assert libro.control_de_cuadre().cuadra


def test_diferencia_negativa_es_una_perdida_anterior() -> None:
    libro = Libro().registrar(
        ev.saldos_iniciales(
            "ini",
            MOMENTO,
            caja=p(500000),
            mercancia_en_camino=CERO,
            inventario=CERO,
            envios_por_pagar=CERO,
            aportes=p(800000),
        )
    )
    assert libro.saldo(Cuenta.UTILIDADES_ANTERIORES) == p(-300000)
    assert libro.patrimonio() == p(500000)
    assert libro.control_de_cuadre().cuadra


def test_saldos_iniciales_vacios_se_rechazan() -> None:
    with pytest.raises(ValorInvalidoError):
        ev.saldos_iniciales(
            "ini",
            MOMENTO,
            caja=CERO,
            mercancia_en_camino=CERO,
            inventario=CERO,
            envios_por_pagar=CERO,
            aportes=CERO,
        )


# --- Aportes, retiros, gastos --------------------------------------------------------------


def test_aporte_retiro_y_gastos() -> None:
    libro = con_aporte(1000000)
    libro = libro.registrar(ev.retiro("retiro", MOMENTO, p(300000)))
    libro = libro.registrar(ev.gasto("g1", MOMENTO, p(40000)))
    libro = libro.registrar(ev.gasto("g2", MOMENTO, p(10000), financiero=True))
    assert libro.saldo(Cuenta.CAJA) == p(650000)
    assert libro.saldo(Cuenta.RETIROS) == p(300000)
    assert libro.saldo(Cuenta.GASTOS_OPERATIVOS) == p(40000)
    assert libro.saldo(Cuenta.GASTOS_FINANCIEROS) == p(10000)
    assert libro.control_de_cuadre().cuadra


@pytest.mark.parametrize("monto", [0, -5])
def test_montos_en_cero_o_negativos_se_rechazan(monto: int) -> None:
    with pytest.raises(ValorInvalidoError):
        ev.aporte("a", MOMENTO, p(monto))
    with pytest.raises(ValorInvalidoError):
        ev.gasto("g", MOMENTO, p(monto))
    with pytest.raises(ValorInvalidoError):
        ev.retiro("r", MOMENTO, p(monto))


# --- Compra, valor confirmado, envíos ------------------------------------------------------


def test_32_valor_confirmado_baja_el_costo_y_devuelve_a_caja() -> None:
    libro = con_aporte().registrar(
        ev.compra("c", MOMENTO, cobrado=p(298228), envio_estimado=p(50985))
    )
    antes = libro.saldo(Cuenta.CAJA)
    libro = libro.registrar(
        ev.confirmar_valor_cobrado(
            "conf", MOMENTO, diferencia=p(-2228), donde=Cuenta.MERCANCIA_EN_CAMINO
        )
    )
    assert libro.saldo(Cuenta.MERCANCIA_EN_CAMINO) == p(346985)
    assert libro.saldo(Cuenta.CAJA) == antes + p(2228)
    assert libro.control_de_cuadre().cuadra


def test_confirmar_que_cobraron_mas_sube_el_costo_y_baja_la_caja() -> None:
    libro = con_aporte().registrar(
        ev.compra("c", MOMENTO, cobrado=p(300000), envio_estimado=p(50000))
    )
    libro = libro.registrar(
        ev.confirmar_valor_cobrado("conf", MOMENTO, diferencia=p(1500), donde=Cuenta.INVENTARIO)
    )
    assert libro.saldo(Cuenta.INVENTARIO) == p(1500)
    assert libro.control_de_cuadre().cuadra


@pytest.mark.parametrize("donde", [Cuenta.CAJA, Cuenta.VENTAS, Cuenta.GASTOS_OPERATIVOS])
def test_confirmar_valor_solo_ajusta_cuentas_de_la_chaqueta(donde: Cuenta) -> None:
    with pytest.raises(ValorInvalidoError):
        ev.confirmar_valor_cobrado("conf", MOMENTO, diferencia=p(100), donde=donde)


def test_confirmar_sin_diferencia_se_rechaza() -> None:
    with pytest.raises(ValorInvalidoError):
        ev.confirmar_valor_cobrado("conf", MOMENTO, diferencia=CERO, donde=Cuenta.INVENTARIO)


def test_37_pago_de_envio_agrupado_reparte_y_ajusta_cada_chaqueta() -> None:
    libro = con_aporte()
    estimados = [50985, 50985, 30591]
    for i, envio in enumerate(estimados):
        libro = libro.registrar(
            ev.compra(f"c{i}", MOMENTO, cobrado=p(300000), envio_estimado=p(envio))
        )
    assert libro.saldo(Cuenta.ENVIOS_POR_PAGAR) == p(132561)
    antes_caja = libro.saldo(Cuenta.CAJA)
    antes_camino = libro.saldo(Cuenta.MERCANCIA_EN_CAMINO)

    pagados = repartir(112167, [4, 4, 2])
    assert pagados == [44867, 44867, 22433]
    partes = [
        ParteEnvio(p(e), p(real), Cuenta.MERCANCIA_EN_CAMINO)
        for e, real in zip(estimados, pagados, strict=True)
    ]
    libro = libro.registrar(ev.pago_envio_grupo("pago", MOMENTO, partes))

    assert libro.saldo(Cuenta.ENVIOS_POR_PAGAR) == CERO
    assert libro.saldo(Cuenta.CAJA) == antes_caja - p(112167)
    assert libro.saldo(Cuenta.MERCANCIA_EN_CAMINO) == antes_camino - p(20394)
    assert libro.control_de_cuadre().cuadra


def test_pago_de_envio_mas_caro_que_el_estimado_sube_el_costo() -> None:
    libro = con_aporte().registrar(
        ev.compra("c", MOMENTO, cobrado=p(300000), envio_estimado=p(50000))
    )
    libro = libro.registrar(
        ev.pago_envio_grupo(
            "pago", MOMENTO, [ParteEnvio(p(50000), p(60000), Cuenta.MERCANCIA_EN_CAMINO)]
        )
    )
    assert libro.saldo(Cuenta.MERCANCIA_EN_CAMINO) == p(360000)
    assert libro.control_de_cuadre().cuadra


def test_pago_de_envio_sin_partes_o_con_cuenta_equivocada_se_rechaza() -> None:
    with pytest.raises(ValorInvalidoError):
        ev.pago_envio_grupo("pago", MOMENTO, [])
    with pytest.raises(ValorInvalidoError):
        ev.pago_envio_grupo("pago", MOMENTO, [ParteEnvio(p(1), p(1), Cuenta.CAJA)])
    with pytest.raises(ValorInvalidoError):
        ev.pago_envio_grupo("pago", MOMENTO, [ParteEnvio(p(-1), p(1), Cuenta.INVENTARIO)])


def test_llegada_y_preparacion_mueven_el_costo_al_inventario() -> None:
    libro = con_aporte().registrar(
        ev.compra("c", MOMENTO, cobrado=p(300000), envio_estimado=p(50000))
    )
    libro = libro.registrar(ev.llegada_a_bogota("l", MOMENTO, p(350000)))
    libro = libro.registrar(ev.preparacion("prep", MOMENTO, p(20000)))
    assert libro.saldo(Cuenta.MERCANCIA_EN_CAMINO) == CERO
    assert libro.saldo(Cuenta.INVENTARIO) == p(370000)
    assert libro.control_de_cuadre().cuadra


# --- Prueba 31: ventas, saldos y cobros ----------------------------------------------------


def libro_con_inventario() -> Libro:
    return (
        con_aporte()
        .registrar(ev.compra("c", MOMENTO, cobrado=p(298228), envio_estimado=p(50985)))
        .registrar(ev.llegada_a_bogota("l", MOMENTO, p(349213)))
    )


def test_31_venta_con_saldo_por_cobrar_y_cobro_posterior() -> None:
    base = libro_con_inventario()
    caja_antes = base.saldo(Cuenta.CAJA)
    libro = base.registrar(
        ev.venta(
            "v",
            MOMENTO,
            precio=p(640000),
            cobrado=p(500000),
            costo_chaqueta=p(349213),
            costos_de_venta=p(15000),
        )
    )
    assert libro.saldo(Cuenta.CAJA) == caja_antes + p(500000) - p(15000)
    assert libro.saldo(Cuenta.SALDOS_POR_COBRAR) == p(140000)
    assert libro.utilidad_neta() == p(640000 - 349213 - 15000)
    libro = libro.registrar(ev.cobro_saldo("cobro", MOMENTO, p(140000)))
    assert libro.saldo(Cuenta.CAJA) == caja_antes + p(640000) - p(15000)
    assert libro.saldo(Cuenta.SALDOS_POR_COBRAR) == CERO
    assert libro.control_de_cuadre().cuadra


def test_venta_por_nequi_sin_ver_la_plata_queda_toda_por_cobrar() -> None:
    libro = libro_con_inventario().registrar(
        ev.venta("v", MOMENTO, precio=p(640000), cobrado=CERO, costo_chaqueta=p(349213))
    )
    assert libro.saldo(Cuenta.SALDOS_POR_COBRAR) == p(640000)
    assert libro.control_de_cuadre().cuadra


def test_venta_con_domicilio_cobrado_va_a_otros_ingresos() -> None:
    libro = libro_con_inventario().registrar(
        ev.venta(
            "v",
            MOMENTO,
            precio=p(600000),
            cobrado=p(620000),
            costo_chaqueta=p(349213),
            domicilio_cobrado=p(20000),
        )
    )
    assert libro.saldo(Cuenta.OTROS_INGRESOS) == p(20000)
    assert libro.saldo(Cuenta.VENTAS) == p(600000)
    assert libro.saldo(Cuenta.SALDOS_POR_COBRAR) == CERO
    assert libro.control_de_cuadre().cuadra


def test_venta_cobrando_mas_de_lo_vendido_se_rechaza() -> None:
    with pytest.raises(ValorInvalidoError):
        ev.venta("v", MOMENTO, precio=p(100), cobrado=p(101), costo_chaqueta=p(50))
    with pytest.raises(ValorInvalidoError):
        ev.venta("v", MOMENTO, precio=p(100), cobrado=p(50), costo_chaqueta=p(-1))


# --- Encargos ------------------------------------------------------------------------------


def test_anticipo_y_entrega_de_un_encargo() -> None:
    libro = libro_con_inventario().registrar(ev.anticipo_encargo("ant", MOMENTO, p(210000)))
    assert libro.saldo(Cuenta.ANTICIPOS_DE_CLIENTES) == p(210000)
    assert libro.utilidad_neta() == CERO  # el anticipo no es ganancia todavía
    libro = libro.registrar(
        ev.entrega_encargo(
            "ent",
            MOMENTO,
            precio_acordado=p(700000),
            anticipo=p(210000),
            cobrado=p(490000),
            costo_chaqueta=p(349213),
        )
    )
    assert libro.saldo(Cuenta.ANTICIPOS_DE_CLIENTES) == CERO
    assert libro.saldo(Cuenta.VENTAS) == p(700000)
    assert libro.saldo(Cuenta.INVENTARIO) == CERO
    assert libro.utilidad_neta() == p(700000 - 349213)
    assert libro.control_de_cuadre().cuadra


def test_entrega_de_encargo_con_saldo_por_cobrar_domicilio_y_costos_de_venta() -> None:
    libro = libro_con_inventario().registrar(ev.anticipo_encargo("ant", MOMENTO, p(210000)))
    libro = libro.registrar(
        ev.entrega_encargo(
            "ent",
            MOMENTO,
            precio_acordado=p(700000),
            anticipo=p(210000),
            cobrado=p(400000),
            costo_chaqueta=p(349213),
            domicilio_cobrado=p(10000),
            costos_de_venta=p(12000),
        )
    )
    assert libro.saldo(Cuenta.SALDOS_POR_COBRAR) == p(100000)
    assert libro.saldo(Cuenta.OTROS_INGRESOS) == p(10000)
    assert libro.saldo(Cuenta.COSTOS_DE_VENTA) == p(12000)
    assert libro.control_de_cuadre().cuadra


def test_entrega_con_anticipo_o_cobro_que_pasan_del_total_se_rechaza() -> None:
    with pytest.raises(ValorInvalidoError):
        ev.entrega_encargo(
            "e",
            MOMENTO,
            precio_acordado=p(100),
            anticipo=p(80),
            cobrado=p(30),
            costo_chaqueta=p(10),
        )


def test_encargo_cancelado_devolviendo_o_reteniendo_el_anticipo() -> None:
    base = con_aporte().registrar(ev.anticipo_encargo("ant", MOMENTO, p(210000)))
    devuelto = base.registrar(
        ev.encargo_cancelado("can", MOMENTO, anticipo=p(210000), devuelto=p(210000))
    )
    assert devuelto.saldo(Cuenta.ANTICIPOS_DE_CLIENTES) == CERO
    assert devuelto.saldo(Cuenta.OTROS_INGRESOS) == CERO
    assert devuelto.saldo(Cuenta.CAJA) == p(5000000)

    retenido = base.registrar(
        ev.encargo_cancelado("can", MOMENTO, anticipo=p(210000), devuelto=p(100000))
    )
    assert retenido.saldo(Cuenta.OTROS_INGRESOS) == p(110000)
    assert retenido.control_de_cuadre().cuadra

    with pytest.raises(ValorInvalidoError):
        ev.encargo_cancelado("can", MOMENTO, anticipo=p(100), devuelto=p(101))


# --- Problemas con reembolso, devoluciones -------------------------------------------------


def test_problema_con_reembolso_parcial_deja_una_perdida() -> None:
    libro = con_aporte().registrar(
        ev.compra("c", MOMENTO, cobrado=p(298228), envio_estimado=p(50985))
    )
    libro = libro.registrar(ev.anular_envio_estimado("sin-envio", MOMENTO, p(50985)))
    assert libro.saldo(Cuenta.ENVIOS_POR_PAGAR) == CERO
    assert libro.saldo(Cuenta.MERCANCIA_EN_CAMINO) == p(298228)
    libro = libro.registrar(
        ev.problema_con_reembolso(
            "prob",
            MOMENTO,
            costo=p(298228),
            reembolsado=p(250000),
            origen=Cuenta.MERCANCIA_EN_CAMINO,
        )
    )
    assert libro.saldo(Cuenta.MERCANCIA_EN_CAMINO) == CERO
    assert libro.saldo(Cuenta.PERDIDAS) == p(48228)
    assert libro.saldo(Cuenta.CAJA) == p(5000000 - 298228 + 250000)
    assert libro.control_de_cuadre().cuadra


def test_problema_con_reembolso_total_no_deja_perdida() -> None:
    libro = libro_con_inventario().registrar(
        ev.problema_con_reembolso(
            "prob", MOMENTO, costo=p(349213), reembolsado=p(349213), origen=Cuenta.INVENTARIO
        )
    )
    assert libro.saldo(Cuenta.PERDIDAS) == CERO
    assert libro.saldo(Cuenta.INVENTARIO) == CERO


def test_problema_ajustado_me_la_quedo_con_el_reembolso() -> None:
    libro = libro_con_inventario().registrar(
        ev.problema_ajustado("aj", MOMENTO, reembolsado=p(20000), origen=Cuenta.INVENTARIO)
    )
    assert libro.saldo(Cuenta.INVENTARIO) == p(329213)
    assert libro.control_de_cuadre().cuadra


@pytest.mark.parametrize("origen", [Cuenta.CAJA, Cuenta.VENTAS, Cuenta.PERDIDAS])
def test_problemas_solo_salen_de_mercancia_inventario_o_costo_de_ventas(origen: Cuenta) -> None:
    with pytest.raises(ValorInvalidoError):
        ev.problema_ajustado("aj", MOMENTO, reembolsado=p(1), origen=origen)
    with pytest.raises(ValorInvalidoError):
        ev.problema_con_reembolso("p", MOMENTO, costo=p(10), reembolsado=p(5), origen=origen)


def test_reembolso_mayor_que_el_costo_se_rechaza() -> None:
    with pytest.raises(ValorInvalidoError):
        ev.problema_con_reembolso(
            "p", MOMENTO, costo=p(10), reembolsado=p(11), origen=Cuenta.INVENTARIO
        )


def test_devolucion_de_un_cliente_con_saldo_pendiente() -> None:
    libro = libro_con_inventario().registrar(
        ev.venta(
            "v",
            MOMENTO,
            precio=p(640000),
            cobrado=p(500000),
            costo_chaqueta=p(349213),
            costos_de_venta=p(15000),
        )
    )
    libro = libro.registrar(
        ev.devolucion_cliente(
            "dev", MOMENTO, devuelto=p(500000), saldo_anulado=p(140000), costo_chaqueta=p(349213)
        )
    )
    assert libro.saldo(Cuenta.SALDOS_POR_COBRAR) == CERO
    assert libro.saldo(Cuenta.INVENTARIO) == p(349213)
    assert libro.saldo(Cuenta.DEVOLUCIONES) == p(640000)
    assert libro.utilidad_neta() == p(-15000)  # solo queda el domicilio que pagué
    assert libro.control_de_cuadre().cuadra


# --- Prueba 43: al azar --------------------------------------------------------------------

CUENTAS_CHAQUETA = [Cuenta.MERCANCIA_EN_CAMINO, Cuenta.INVENTARIO, Cuenta.COSTO_DE_VENTAS]
Fabrica = Callable[[str], Asiento]


@st.composite
def operaciones(draw: st.DrawFn) -> Fabrica:  # noqa: PLR0911 - una rama por evento
    plata = st.integers(min_value=1, max_value=10**8)
    pequena = st.integers(min_value=0, max_value=10**6)
    tipo = draw(
        st.sampled_from(
            [
                "saldos",
                "aporte",
                "retiro",
                "gasto",
                "compra",
                "confirmar",
                "pago_envio",
                "llegada",
                "preparacion",
                "venta",
                "cobro",
                "anticipo",
                "entrega",
                "cancelado",
                "sin_envio",
                "reembolso",
                "ajustado",
                "devolucion",
            ]
        )
    )
    m = MOMENTO
    if tipo == "saldos":
        caja, camino, inv, env, aportes = (
            draw(plata),
            draw(pequena),
            draw(pequena),
            draw(pequena),
            draw(pequena),
        )
        return lambda i: ev.saldos_iniciales(
            i,
            m,
            caja=p(caja),
            mercancia_en_camino=p(camino),
            inventario=p(inv),
            envios_por_pagar=p(env),
            aportes=p(aportes),
        )
    if tipo in {"aporte", "retiro", "preparacion", "cobro", "anticipo", "sin_envio", "llegada"}:
        monto = draw(plata)
        funcion = {
            "aporte": ev.aporte,
            "retiro": ev.retiro,
            "preparacion": ev.preparacion,
            "cobro": ev.cobro_saldo,
            "anticipo": ev.anticipo_encargo,
            "sin_envio": ev.anular_envio_estimado,
            "llegada": ev.llegada_a_bogota,
        }[tipo]
        return lambda i: funcion(i, m, p(monto))
    if tipo == "gasto":
        monto, financiero = draw(plata), draw(st.booleans())
        return lambda i: ev.gasto(i, m, p(monto), financiero=financiero)
    if tipo == "compra":
        cobrado, envio = draw(plata), draw(plata)
        return lambda i: ev.compra(i, m, cobrado=p(cobrado), envio_estimado=p(envio))
    if tipo == "confirmar":
        diferencia = draw(st.integers(min_value=-(10**6), max_value=10**6).filter(bool))
        donde = draw(st.sampled_from([*CUENTAS_CHAQUETA, Cuenta.PERDIDAS]))
        return lambda i: ev.confirmar_valor_cobrado(i, m, diferencia=p(diferencia), donde=donde)
    if tipo == "pago_envio":
        partes = draw(
            st.lists(
                st.tuples(plata, pequena, st.sampled_from([*CUENTAS_CHAQUETA, Cuenta.PERDIDAS])),
                min_size=1,
                max_size=4,
            )
        )
        return lambda i: ev.pago_envio_grupo(
            i, m, [ParteEnvio(p(e), p(r), donde) for e, r, donde in partes]
        )
    if tipo in {"venta", "entrega"}:
        precio, domicilio, costo, costos_venta = (
            draw(plata),
            draw(pequena),
            draw(plata),
            draw(pequena),
        )
        total = precio + domicilio
        if tipo == "venta":
            cobrado = draw(st.integers(min_value=0, max_value=total))
            return lambda i: ev.venta(
                i,
                m,
                precio=p(precio),
                cobrado=p(cobrado),
                costo_chaqueta=p(costo),
                domicilio_cobrado=p(domicilio),
                costos_de_venta=p(costos_venta),
            )
        anticipo = draw(st.integers(min_value=0, max_value=total))
        cobrado = draw(st.integers(min_value=0, max_value=total - anticipo))
        return lambda i: ev.entrega_encargo(
            i,
            m,
            precio_acordado=p(precio),
            anticipo=p(anticipo),
            cobrado=p(cobrado),
            costo_chaqueta=p(costo),
            domicilio_cobrado=p(domicilio),
            costos_de_venta=p(costos_venta),
        )
    if tipo == "cancelado":
        anticipo = draw(plata)
        devuelto = draw(st.integers(min_value=0, max_value=anticipo))
        return lambda i: ev.encargo_cancelado(i, m, anticipo=p(anticipo), devuelto=p(devuelto))
    if tipo == "reembolso":
        costo = draw(plata)
        reembolsado = draw(st.integers(min_value=0, max_value=costo))
        origen = draw(st.sampled_from(CUENTAS_CHAQUETA))
        return lambda i: ev.problema_con_reembolso(
            i, m, costo=p(costo), reembolsado=p(reembolsado), origen=origen
        )
    if tipo == "ajustado":
        reembolsado, origen = draw(plata), draw(st.sampled_from(CUENTAS_CHAQUETA))
        return lambda i: ev.problema_ajustado(i, m, reembolsado=p(reembolsado), origen=origen)
    devuelto, saldo, costo = draw(pequena), draw(pequena), draw(plata)
    return lambda i: ev.devolucion_cliente(
        i, m, devuelto=p(devuelto), saldo_anulado=p(saldo), costo_chaqueta=p(costo)
    )


def revisar_propiedades(fabricas: list[Fabrica], indice_a_anular: int) -> None:
    libro = Libro()
    for numero, fabrica in enumerate(fabricas):
        libro = libro.registrar(fabrica(f"a{numero}"))
        # Cada asiento cuadra (se valida al crearlo) y el balance cuadra siempre.
        for asiento in libro.asientos:
            assert asiento.total_debitos == asiento.total_creditos
        assert libro.activos() == libro.pasivos() + libro.control_de_cuadre().esperado
        assert libro.control_de_cuadre().cuadra

    # "Corregir" un registro deja los saldos como si nunca hubiera existido.
    k = indice_a_anular % len(libro.asientos)
    sin_el = Libro(libro.asientos[:k] + libro.asientos[k + 1 :])
    anulado = libro.anular(libro.asientos[k].id, "anula", MOMENTO, "prueba")
    assert saldos(anulado) == saldos(sin_el)
    assert anulado.control_de_cuadre().cuadra


listas = st.lists(operaciones(), min_size=1, max_size=12)
indices = st.integers(min_value=0, max_value=1000)
sin_chequeos = [HealthCheck.too_slow, HealthCheck.data_too_large]


@settings(max_examples=100, deadline=None, suppress_health_check=sin_chequeos)
@given(fabricas=listas, indice=indices)
def test_43_propiedades_contables_al_azar(fabricas: list[Fabrica], indice: int) -> None:
    revisar_propiedades(fabricas, indice)


@pytest.mark.lento
@settings(max_examples=3000, deadline=None, suppress_health_check=sin_chequeos)
@given(fabricas=listas, indice=indices)
def test_43_propiedades_contables_con_miles_de_casos(fabricas: list[Fabrica], indice: int) -> None:
    revisar_propiedades(fabricas, indice)


def test_precio_de_venta_o_acordado_en_cero_se_rechaza() -> None:
    with pytest.raises(ValorInvalidoError):
        ev.venta("v", MOMENTO, precio=CERO, cobrado=CERO, costo_chaqueta=p(10))
    with pytest.raises(ValorInvalidoError):
        ev.entrega_encargo(
            "e", MOMENTO, precio_acordado=CERO, anticipo=CERO, cobrado=CERO, costo_chaqueta=p(10)
        )
