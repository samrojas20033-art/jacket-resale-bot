"""Vista previa pública de un link (título, foto principal y precio), como al pegarlo en WhatsApp.

Es una sola consulta a la página que el usuario pegó, sin recorrer el sitio. Si el sitio la
bloquea (403, 429...), no se insiste: se devuelve un motivo en sencillo y el panel pide
completar los datos a mano. Los textos son de afuera (no confiables): aquí solo se limpian;
quien los muestre debe escaparlos.
"""

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin

from integraciones.red import (
    ErrorDeRedError,
    LinkNoPermitidoError,
    Resolver,
    RespuestaCruda,
    Transporte,
    obtener,
    resolver_real,
    transporte_real,
)
from nucleo.dinero import CentavosUSD, Pesos, ValorInvalidoError, leer_dolares, leer_pesos

LARGO_TITULO = 200
LARGO_PRECIO = 40
_ESPACIOS = re.compile(r"\s+")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
MOTIVO_GENERICO = "No pude leer la vista previa de ese link: completa los datos a mano."


@dataclass(frozen=True, slots=True)
class VistaPrevia:
    url: str
    titulo: str | None
    imagen_url: str | None
    precio_texto: str | None
    moneda: str | None
    precio_usd: CentavosUSD | None
    precio_cop: Pesos | None


@dataclass(frozen=True, slots=True)
class ResultadoVistaPrevia:
    """`vista` trae lo que se pudo leer; si no hay nada, `motivo` explica por qué."""

    vista: VistaPrevia | None
    motivo: str | None


def _limpiar(texto: object, largo: int) -> str | None:
    if not isinstance(texto, str):
        return None
    limpio = _ESPACIOS.sub(" ", _CONTROL.sub("", texto)).strip()
    return limpio[:largo] or None


class _Lector(HTMLParser):
    """Junta las etiquetas `meta`, el `<title>` y los bloques JSON-LD; ignora todo lo demás."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.titulo = ""
        self.json_ld: list[str] = []
        self._en_titulo = False
        self._en_json_ld = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        atributos = {k.lower(): v or "" for k, v in attrs}
        if tag == "meta":
            clave = (atributos.get("property") or atributos.get("name") or "").lower()
            contenido = atributos.get("content", "")
            if clave and contenido and clave not in self.meta:
                self.meta[clave] = contenido
        elif tag == "title" and not self.titulo:
            self._en_titulo = True
        elif tag == "script" and "ld+json" in atributos.get("type", "").lower():
            self._en_json_ld = True
            self.json_ld.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._en_titulo = False
        elif tag == "script":
            self._en_json_ld = False

    def handle_data(self, data: str) -> None:
        if self._en_titulo and len(self.titulo) < 1000:
            self.titulo += data
        elif self._en_json_ld and len(self.json_ld[-1]) < 200_000:
            self.json_ld[-1] += data


def _ofertas(nodo: object, hallazgos: list[tuple[str, str | None]]) -> None:
    """Busca precio y moneda dentro de un JSON-LD de producto (lista, `@graph` u oferta)."""
    if isinstance(nodo, list):
        for item in nodo:  # pyright: ignore[reportUnknownVariableType]
            _ofertas(item, hallazgos)
    elif isinstance(nodo, dict):
        datos: dict[str, object] = nodo  # pyright: ignore[reportUnknownVariableType]
        precio = datos.get("price", datos.get("lowPrice"))
        if isinstance(precio, str | int) and not isinstance(precio, bool):
            moneda = datos.get("priceCurrency")
            hallazgos.append((str(precio), moneda if isinstance(moneda, str) else None))
        for clave in ("offers", "@graph"):
            if clave in datos:
                _ofertas(datos[clave], hallazgos)


def _precio_json_ld(bloques: list[str]) -> tuple[str, str | None] | None:
    for bloque in bloques:
        try:
            datos = json.loads(bloque, parse_float=str)
        except json.JSONDecodeError, RecursionError:
            continue
        hallazgos: list[tuple[str, str | None]] = []
        _ofertas(datos, hallazgos)
        if hallazgos:
            return hallazgos[0]
    return None


def _a_dinero(precio: str, moneda: str | None) -> tuple[CentavosUSD | None, Pesos | None]:
    try:
        if moneda == "USD":
            return leer_dolares(precio), None
        if moneda == "COP":
            enteros = re.fullmatch(r"(\d+)\.\d{1,2}", precio)  # '1200000.00' → '1200000'
            return None, leer_pesos(enteros.group(1) if enteros else precio)
    except ValorInvalidoError:
        return None, None
    return None, None


def _decodificar(respuesta_cuerpo: bytes, tipo: str) -> str:
    codificacion = "utf-8"
    encontrado = re.search(r"charset=([\w-]+)", tipo, re.IGNORECASE)
    if encontrado:
        codificacion = encontrado.group(1)
    try:
        return respuesta_cuerpo.decode(codificacion, errors="replace")
    except LookupError:
        return respuesta_cuerpo.decode("utf-8", errors="replace")


def leer_html(html: str, url_final: str) -> VistaPrevia | None:
    """Saca título, foto y precio de una página; `None` si no hay nada útil."""
    lector = _Lector()
    lector.feed(html)
    lector.close()
    meta = lector.meta
    titulo = _limpiar(
        meta.get("og:title") or meta.get("twitter:title") or lector.titulo, LARGO_TITULO
    )
    imagen = meta.get("og:image:secure_url") or meta.get("og:image") or meta.get("twitter:image")
    imagen_url = None
    if imagen:
        candidata = urljoin(url_final, imagen.strip())
        if candidata.lower().startswith(("http://", "https://")) and len(candidata) <= 2048:
            imagen_url = candidata
    precio = meta.get("product:price:amount") or meta.get("og:price:amount")
    moneda = meta.get("product:price:currency") or meta.get("og:price:currency")
    if precio is None:
        encontrado = _precio_json_ld(lector.json_ld)
        precio, moneda = encontrado if encontrado else (None, None)
    precio_texto = _limpiar(precio, LARGO_PRECIO)
    moneda = (_limpiar(moneda, 3) or "").upper() or None
    usd, cop = _a_dinero(precio_texto, moneda) if precio_texto else (None, None)
    if not (titulo or imagen_url or precio_texto):
        return None
    return VistaPrevia(url_final, titulo, imagen_url, precio_texto, moneda, usd, cop)


def leer_vista_previa(
    url: str,
    *,
    transporte: Transporte = transporte_real,
    resolver: Resolver = resolver_real,
) -> ResultadoVistaPrevia:
    """Lee la vista previa pública de `url`: una sola consulta, sin reintentos.

    Un link no permitido lanza `LinkNoPermitidoError` (el panel lo muestra como error del
    link). Cualquier otro problema devuelve `vista=None` con el motivo en sencillo.
    """
    try:
        respuesta = obtener(
            url, transporte=transporte, resolver=resolver, timeout_s=8.0, reintentos=0
        )
    except LinkNoPermitidoError:
        raise
    except ErrorDeRedError:
        return ResultadoVistaPrevia(
            None, "No pude conectarme con ese sitio: completa los datos a mano."
        )
    if respuesta.estado in (401, 403, 429):
        return ResultadoVistaPrevia(
            None, "Ese sitio no deja leer la vista previa: completa los datos a mano."
        )
    if respuesta.estado != 200:
        return ResultadoVistaPrevia(None, MOTIVO_GENERICO)
    tipo = respuesta.encabezados.get("content-type", "")
    if "html" not in tipo.lower():
        return ResultadoVistaPrevia(None, MOTIVO_GENERICO)
    vista = leer_html(_decodificar(respuesta.cuerpo, tipo), respuesta.url_final)
    if vista is None:
        return ResultadoVistaPrevia(None, MOTIVO_GENERICO)
    return ResultadoVistaPrevia(vista, None)


# --- Versión simulada (pruebas y modo demostración) -------------------------------------


def transporte_simulado(html: str, estado: int = 200) -> Transporte:
    """Un transporte que responde siempre con esta página, sin internet."""

    def transporte(url: str, timeout_s: float, max_bytes: int) -> RespuestaCruda:
        del url, timeout_s, max_bytes
        return RespuestaCruda(estado, {"Content-Type": "text/html; charset=utf-8"}, html.encode())

    return transporte
