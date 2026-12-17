"""Un eBay inventado para el modo demostración: responde categorías, marcas, búsquedas, detalles,
tallas y seguimiento sin salir a internet.

Con `con_cambios` ya «pasó el tiempo»: un anuncio bajó de precio y otro terminó. Las fotos apuntan
a `ejemplo.invalid`, que no existe: el panel no las carga.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from integraciones.ebay import RUTA_BUSQUEDA, RUTA_TOKEN, Credenciales
from integraciones.red import RespuestaCruda, TransporteApi
from nucleo.fechas import Reloj, ahora_utc
from nucleo.marcas import normalizar_nombre

CREDENCIALES = Credenciales("simulado", "simulado")
DOMINIO_DE_LAS_FOTOS = "ejemplo.invalid"
_BASE = 900_000_000_000  # números de anuncio inventados
_GRUPO = "900000000500"
_CATEGORIA = "57988"


@dataclass(frozen=True, slots=True)
class _Ejemplo:
    numero: int
    marca: str
    titulo: str
    estilo: str
    precio: str
    envio: str = "12.00"
    talla: str = "M"
    condicion: str = "2990"
    compra: str = "FIXED_PRICE"
    fotos: int = 8
    baja_a: str | None = None  # el precio cuando «pasa el tiempo»
    termina: bool = False  # deja de estar cuando «pasa el tiempo»
    solo_referencia: bool = False  # solo sale en la consulta diaria de precios


_EJEMPLOS = (
    _Ejemplo(1, "Barbour", "Barbour Beaufort waxed jacket M (ejemplo)", "Waxed Jacket", "68.00"),
    _Ejemplo(
        2,
        "Barbour",
        "Barbour Liddesdale quilted jacket L (ejemplo)",
        "Quilted Jacket",
        "58.00",
        talla="L",
        baja_a="44.00",
    ),
    _Ejemplo(
        3,
        "Barbour",
        "Barbour Bedale waxed jacket M (ejemplo)",
        "Waxed Jacket",
        "130.00",
        "15.00",
        compra="BEST_OFFER",
    ),
    _Ejemplo(
        4,
        "Barbour",
        "Barbour Ashby waxed jacket L en subasta (ejemplo)",
        "Waxed Jacket",
        "31.00",
        talla="L",
        compra="AUCTION",
    ),
    _Ejemplo(
        5,
        "Barbour",
        "Barbour waxed jacket M muy barata (ejemplo)",
        "Waxed Jacket",
        "22.00",
        fotos=3,
    ),
    _Ejemplo(6, "Barbour", "Barbour Bedale style jacket M (ejemplo)", "Waxed Jacket", "35.00"),
    _Ejemplo(7, "Barbour", "Barbour quilted gilet M (ejemplo)", "Gilet", "30.00"),
    _Ejemplo(
        8,
        "Belstaff",
        "Belstaff Trialmaster waxed jacket L (ejemplo)",
        "Waxed Jacket",
        "62.00",
        talla="L",
        termina=True,
    ),
    _Ejemplo(
        9,
        "Arc’teryx",
        "Arc’teryx Beta shell jacket M (ejemplo)",
        "Shell Jacket",
        "75.00",
        condicion="1500",
    ),
    *(
        _Ejemplo(
            20 + indice,
            "Barbour",
            f"Barbour waxed jacket M de referencia {indice + 1} (ejemplo)",
            "Waxed Jacket",
            precio,
            solo_referencia=True,
        )
        for indice, precio in enumerate(("135.00", "150.00", "160.00", "175.00", "190.00"))
    ),
)

# Un anuncio con varias tallas: se busca como uno solo y se lee su grupo.
_VARIACIONES = (("S", "40.00"), ("M", "56.00"), ("XL", "38.00"))


def _numero(ejemplo: int) -> str:
    return str(_BASE + ejemplo)


def _fotos(numero: str, cuantas: int) -> dict[str, Any]:
    urls = [f"https://{DOMINIO_DE_LAS_FOTOS}/{numero}-{n}.jpg" for n in range(cuantas)]
    return {
        "image": {"imageUrl": urls[0]},
        "additionalImages": [{"imageUrl": u} for u in urls[1:]],
    }


def _anuncio(
    identificador: str,
    titulo: str,
    marca: str,
    estilo: str,
    talla: str,
    precio: str,
    envio: str,
    *,
    condicion: str = "2990",
    compra: str = "FIXED_PRICE",
    fotos: int = 8,
) -> dict[str, Any]:
    numero = identificador.split("|")[1]
    dinero = {"value": precio, "currency": "USD"}
    datos: dict[str, Any] = {
        "itemId": identificador,
        "title": titulo,
        "conditionId": condicion,
        "buyingOptions": [compra],
        "itemWebUrl": f"https://www.ebay.com/itm/{numero}",
        "seller": {"feedbackPercentage": "99.4", "feedbackScore": 420},
        "shippingOptions": [{"shippingCost": {"value": envio, "currency": "USD"}}],
        "localizedAspects": [
            {"name": "Brand", "value": marca},
            {"name": "Size", "value": talla},
            {"name": "Style", "value": estilo},
        ],
        "shortDescription": "Pit to pit 23 in",
        **_fotos(numero, fotos),
    }
    datos["currentBidPrice" if compra == "AUCTION" else "price"] = dinero
    return datos


def anuncio_de_link(numero: str) -> dict[str, Any]:
    """El que responde «Leer link» en la demostración, con el número que se pegó."""
    return _anuncio(
        f"v1|{numero}|0",
        "Barbour Bedale quilted jacket M (ejemplo simulado)",
        "Barbour",
        "Quilted Jacket",
        "M",
        "45.00",
        "15.00",
        fotos=1,
    )


def _taxonomia(ruta: str, consulta: Mapping[str, str]) -> dict[str, Any]:
    if ruta.endswith("get_default_category_tree_id"):
        return {"categoryTreeId": "0"}
    persona = "Women" if consulta.get("q", "").startswith("women") else "Men"
    categoria = {"categoryId": _CATEGORIA, "categoryName": "Coats, Jackets & Vests"}
    arriba = [{"categoryName": f"{persona}'s Clothing"}, {"categoryName": persona}]
    return {"categorySuggestions": [{"category": categoria, "categoryTreeNodeAncestors": arriba}]}


def _marcas(consulta: Mapping[str, str]) -> dict[str, Any]:
    valores = [{"localizedAspectValue": consulta.get("q", ""), "matchCount": 5}]
    aspecto = {"localizedAspectName": "Brand", "aspectValueDistributions": valores}
    return {"total": 5, "refinement": {"aspectDistributions": [aspecto]}}


class _EBayDeEjemplo:
    def __init__(self, con_cambios: bool, ahora: datetime) -> None:
        self._con_cambios = con_cambios
        self._ahora = ahora

    def _completo(self, e: _Ejemplo) -> dict[str, Any]:
        precio = e.baja_a if self._con_cambios and e.baja_a else e.precio
        datos = _anuncio(
            f"v1|{_numero(e.numero)}|0",
            e.titulo,
            e.marca,
            e.estilo,
            e.talla,
            precio,
            e.envio,
            condicion=e.condicion,
            compra=e.compra,
            fotos=e.fotos,
        )
        if e.compra == "AUCTION":
            datos["itemEndDate"] = (self._ahora + timedelta(days=2)).isoformat()
        if self._con_cambios and e.termina:
            datos["estimatedAvailabilities"] = [{"estimatedAvailabilityStatus": "OUT_OF_STOCK"}]
        return datos

    def _variaciones(self) -> list[dict[str, Any]]:
        return [
            _anuncio(
                f"v1|{_GRUPO}|{n}",
                "Barbour Powell quilted jacket varias tallas (ejemplo)",
                "Barbour",
                "Quilted Jacket",
                talla,
                precio,
                "10.00",
            )
            for n, (talla, precio) in enumerate(_VARIACIONES, start=1)
        ]

    def _busqueda(self, consulta: Mapping[str, str]) -> dict[str, Any]:
        marca = normalizar_nombre(consulta.get("aspect_filter", "").partition("Brand:{")[2][:-1])
        filtro = consulta.get("filter", "")
        referencia = "price:[" not in filtro
        hallados: list[dict[str, Any]] = []
        for e in _EJEMPLOS:
            if normalizar_nombre(e.marca) != marca or (self._con_cambios and e.termina):
                continue
            if (e.solo_referencia and not referencia) or (referencia and e.compra == "AUCTION"):
                continue
            hallados.append(self._completo(e))
        if marca == "barbour" and "FIXED_PRICE" in filtro:
            primera = self._variaciones()[0]
            grupo = f"https://api.ebay.com{RUTA_BUSQUEDA}?item_group_id={_GRUPO}"
            hallados.append({**primera, "itemGroupHref": grupo})
        return {"total": len(hallados), "itemSummaries": hallados}

    def _uno(self, identificador: str) -> dict[str, Any]:
        for e in _EJEMPLOS:
            if identificador == f"v1|{_numero(e.numero)}|0":
                return self._completo(e)
        for variacion in self._variaciones():
            if variacion["itemId"] == identificador:
                return variacion
        partes = identificador.split("|")
        return anuncio_de_link(partes[1] if len(partes) == 3 else _numero(0))

    def responder(self, ruta: str, consulta: Mapping[str, str]) -> dict[str, Any]:
        if ruta == RUTA_TOKEN:
            return {"access_token": "simulado", "expires_in": 7200}  # nosec B105
        if ruta.startswith("/commerce/"):
            return _taxonomia(ruta, consulta)
        if ruta == RUTA_BUSQUEDA:
            refinar = consulta.get("fieldgroups") == "ASPECT_REFINEMENTS"
            return _marcas(consulta) if refinar else self._busqueda(consulta)
        if ruta.endswith("get_items_by_item_group"):
            return {"items": self._variaciones()}
        if ruta == "/buy/browse/v1/item/":
            pedidos = consulta.get("item_ids", "").split(",")
            return {"items": [self._uno(i) for i in pedidos]}
        return self._uno(unquote(ruta.rsplit("/", 1)[1]))


def transporte_de_ejemplo(
    *, con_cambios: bool = False, reloj: Reloj | None = None
) -> TransporteApi:
    falso = _EBayDeEjemplo(con_cambios, ahora_utc(reloj))

    def transporte(
        metodo: str,
        url: str,
        encabezados: Mapping[str, str],
        cuerpo: bytes | None,
        timeout_s: float,
        max_bytes: int,
    ) -> RespuestaCruda:
        del metodo, encabezados, cuerpo, timeout_s, max_bytes
        partes = urlsplit(url)
        consulta = {k: v[0] for k, v in parse_qs(partes.query).items()}
        respuesta = falso.responder(partes.path, consulta)
        return RespuestaCruda(200, {}, json.dumps(respuesta).encode())

    return transporte
