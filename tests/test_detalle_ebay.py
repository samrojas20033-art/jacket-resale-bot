"""Paso 6a de la Fase 2: detalle de un anuncio, variaciones y link con número clásico.

Todo con respuestas de ejemplo: sin internet.
"""

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from integraciones import ebay, ebay_detalle
from integraciones.red import RespuestaCruda
from nucleo.dinero import CentavosUSD
from nucleo.enlaces_ebay import LinkEbay, leer_link

AHORA = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)


def detalle(numero: int = 1, **otros: Any) -> dict[str, Any]:
    datos: dict[str, Any] = {
        "itemId": f"v1|{numero}|0",
        "title": "Barbour Bedale Waxed Jacket",
        "conditionId": "2990",
        "price": {"value": "80.00", "currency": "USD"},
        "buyingOptions": ["FIXED_PRICE", "BEST_OFFER"],
        "itemWebUrl": f"https://www.ebay.com/itm/{numero}",
        "seller": {"username": "vendedor-secreto", "feedbackPercentage": "99.5",
                   "feedbackScore": 300},
        "shippingOptions": [
            {"shippingCost": {"value": "15.00", "currency": "USD"}},
            {"shippingCost": {"value": "10.00", "currency": "USD"}},
        ],
        "localizedAspects": [{"name": "Brand", "value": "Barbour"},
                             {"name": "Size", "value": "M"}],
        "description": "<style>p{color:red}</style><p>Pit&nbsp;to pit: <b>23</b> inches</p>"
                       "<script>alert(1)</script>",
        "image": {"imageUrl": "https://i.ebayimg.com/1.jpg"},
        "additionalImages": [{"imageUrl": "https://i.ebayimg.com/2.jpg"},
                             {"imageUrl": "http://sin-candado.example/3.jpg"},
                             {"imageUrl": "https://i.ebayimg.com/1.jpg"}],
    }  # fmt: skip
    datos.update(otros)
    return datos


class EBayFalso:
    def __init__(self, *respuestas: tuple[int, object]) -> None:
        self.fila = list(respuestas)
        self.vistas: list[tuple[str, dict[str, str]]] = []

    def __call__(
        self,
        metodo: str,
        url: str,
        encabezados: Mapping[str, str],
        cuerpo: bytes | None,
        timeout_s: float,
        max_bytes: int,
    ) -> RespuestaCruda:
        del metodo, encabezados, cuerpo, timeout_s, max_bytes
        partes = urlsplit(url)
        if partes.path == ebay.RUTA_TOKEN:
            estado, datos = 200, {"access_token": "ficha", "expires_in": 7200}
        else:
            self.vistas.append((partes.path, {k: v[0] for k, v in parse_qs(partes.query).items()}))
            estado, datos = self.fila.pop(0)
        return RespuestaCruda(estado, {}, json.dumps(datos).encode())


def cliente(falso: EBayFalso) -> ebay.ClienteEbay:
    return ebay.ClienteEbay(
        ebay.Credenciales("id-inventado", "x"),
        zip_casillero="33126",
        almacen=ebay.AlmacenEnMemoria(),
        antes_de_llamar=lambda _grupo: None,
        transporte=falso,
        reloj=lambda: AHORA,
        dormir=lambda _s: None,
    )


def test_el_detalle_trae_aspectos_fotos_envio_y_reputacion_sin_el_vendedor() -> None:
    falso = EBayFalso((200, detalle()))
    leido = ebay_detalle.leer(cliente(falso), "v1|1|0")
    assert falso.vistas == [("/buy/browse/v1/item/v1%7C1%7C0", {})]
    assert leido is not None
    assert leido.aspectos == {"Brand": "Barbour", "Size": "M"}
    assert leido.precio == CentavosUSD(8000)
    assert leido.envio == CentavosUSD(1000)  # la opción más barata
    assert leido.tipo == "mejor_oferta"
    assert leido.fotos == ("https://i.ebayimg.com/1.jpg", "https://i.ebayimg.com/2.jpg")
    assert leido.positivas == Decimal("99.5")
    assert leido.calificaciones == 300
    assert "23" in leido.descripcion
    assert "alert" not in leido.descripcion
    assert "color" not in leido.descripcion
    assert leido.disponible
    assert "vendedor-secreto" not in repr(leido)


def test_marca_talla_y_color_sueltos_completan_los_aspectos() -> None:
    datos = detalle(localizedAspects=[], brand="Barbour", size="L", color="Olive")
    leido = ebay_detalle.interpretar(datos, AHORA)
    assert leido is not None
    assert leido.aspectos == {"Brand": "Barbour", "Size": "L", "Color": "Olive"}


def test_una_subasta_trae_la_puja_actual_y_la_hora_de_cierre() -> None:
    datos = detalle(buyingOptions=["AUCTION"], currentBidPrice={"value": "33.5", "currency": "USD"},
                    itemEndDate="2026-12-05T10:00:00.000Z")  # fmt: skip
    del datos["price"]
    leido = ebay_detalle.interpretar(datos, AHORA)
    assert leido is not None
    assert (leido.tipo, leido.precio) == ("subasta", CentavosUSD(3350))
    assert leido.cierra == datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "cambio",
    [
        {"itemEndDate": "2026-12-01T10:00:00.000Z"},
        {"estimatedAvailabilities": [{"estimatedAvailabilityStatus": "OUT_OF_STOCK"}]},
    ],
)
def test_un_anuncio_terminado_o_agotado_no_esta_disponible(cambio: dict[str, Any]) -> None:
    leido = ebay_detalle.interpretar(detalle(**cambio), AHORA)
    assert leido is not None
    assert not leido.disponible


@pytest.mark.parametrize(
    "cambio", [{"conditionId": "3010"}, {"price": {"value": "8", "currency": "GBP"}}]
)
def test_un_detalle_que_no_sirve_no_devuelve_nada(cambio: dict[str, Any]) -> None:
    assert ebay_detalle.interpretar(detalle(**cambio), AHORA) is None


def test_si_cambia_la_forma_del_detalle_se_avisa() -> None:
    with pytest.raises(ebay.RespuestaEbayInvalidaError):
        ebay_detalle.leer(cliente(EBayFalso((200, {"otra": "forma"}))), "v1|1|0")


@pytest.mark.parametrize("identificador", ["..", "v1|1", "v1|1|0/../x", "123"])
def test_un_numero_raro_no_sale_a_internet(identificador: str) -> None:
    falso = EBayFalso()
    with pytest.raises(ebay.RespuestaEbayInvalidaError, match="anuncio"):
        ebay_detalle.leer(cliente(falso), identificador)
    assert falso.vistas == []


def test_un_anuncio_que_ya_no_existe_se_distingue() -> None:
    falso = EBayFalso((404, {"errors": [{"errorId": 11001}]}))
    with pytest.raises(ebay.NoExisteError):
        ebay_detalle.leer(cliente(falso), "v1|1|0")


# --- Variaciones ---------------------------------------------------------------------------


def grupo(*tallas: str) -> dict[str, Any]:
    items = [
        detalle(
            500,
            itemId=f"v1|500|{n}",
            price={"value": f"{80 + n}.00", "currency": "USD"},
            localizedAspects=[{"name": "Brand", "value": "Barbour"},
                              {"name": "Size", "value": talla}],
        )
        for n, talla in enumerate(tallas, start=1)
    ]  # fmt: skip
    for item in items:
        del item["description"]
    comun = {"description": "<p>pit to pit 22 in</p>", "itemIds": [i["itemId"] for i in items]}
    return {"items": items, "commonDescriptions": [comun]}


def test_cada_variacion_trae_su_precio_su_numero_y_la_descripcion_comun() -> None:
    falso = EBayFalso((200, grupo("S", "M")))
    referencia = "https://api.ebay.com/buy/browse/v1/item/get_items_by_item_group?item_group_id=500"
    leidas = ebay_detalle.leer_grupo(cliente(falso), referencia)
    assert falso.vistas == [
        ("/buy/browse/v1/item/get_items_by_item_group", {"item_group_id": "500"})
    ]
    assert [(v.id_externo, v.precio.valor, v.aspectos["Size"]) for v in leidas] == [
        ("v1|500|1", 8100, "S"),
        ("v1|500|2", 8200, "M"),
    ]
    assert all("22" in v.descripcion for v in leidas)


@pytest.mark.parametrize(
    "referencia",
    ["https://malo.example/?item_group_id=abc", "https://api.ebay.com/buy/x", ""],
)
def test_de_la_referencia_del_grupo_solo_se_usa_su_numero(referencia: str) -> None:
    falso = EBayFalso()
    with pytest.raises(ebay.RespuestaEbayInvalidaError):
        ebay_detalle.leer_grupo(cliente(falso), referencia)
    assert falso.vistas == []


# --- Link con el número clásico ------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "esperado"),
    [
        ("https://www.ebay.com/itm/123456789012", LinkEbay("123456789012", None)),
        (
            "https://ebay.com/itm/barbour-jacket-m/123456789012?hash=item1&var=600000000001",
            LinkEbay("123456789012", "600000000001"),
        ),
        ("https://www.ebay.com/itm/123456789012?var=0", LinkEbay("123456789012", None)),
        ("https://www.ebay.com/sch/i.html?_nkw=barbour", None),
        ("https://www.ebay.com.malo.example/itm/123456789012", None),
        ("https://www.etsy.com/itm/123456789012", None),
        ("ftp://www.ebay.com/itm/123456789012", None),
        ("http://[abc", None),
    ],
)
def test_leer_el_numero_de_un_link(url: str, esperado: LinkEbay | None) -> None:
    assert leer_link(url) == esperado


def test_un_link_con_variacion_la_pide_junto() -> None:
    falso = EBayFalso((200, detalle()))
    leidos = ebay_detalle.leer_por_link(cliente(falso), LinkEbay("123456789012", "6000"))
    assert falso.vistas == [
        (
            "/buy/browse/v1/item/get_item_by_legacy_id",
            {"legacy_item_id": "123456789012", "legacy_variation_id": "6000"},
        )
    ]
    assert len(leidos) == 1


def test_un_link_a_un_anuncio_con_variaciones_sin_decir_cual_trae_todas() -> None:
    falso = EBayFalso((400, {"errors": [{"errorId": 11006}]}), (200, grupo("M", "L")))
    leidos = ebay_detalle.leer_por_link(cliente(falso), LinkEbay("500", None))
    assert falso.vistas[1][1] == {"item_group_id": "500"}
    assert [v.aspectos["Size"] for v in leidos] == ["M", "L"]
