"""El listado público `/products.json` de una tienda hecha en Shopify.

Solo entrega lo que está a la venta y solo datos del anuncio: ni la descripción ni nada de quien
vende. El transporte ya trae el ritmo y el nombre del programa (`integraciones.tienda`).
"""

import json
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote, urlsplit

from integraciones import red
from nucleo import permiso
from nucleo.dinero import ValorInvalidoError, leer_dolares
from nucleo.fuentes import AnuncioDeFuente
from nucleo.permiso import Resultado

POR_PAGINA = 250
PAGINAS_MAXIMAS = 20
# Un listado de 250 productos trae sus descripciones: pesa mucho más que una página.
TAMANO_MAXIMO = 16 * 1024 * 1024
_FOTOS_MAXIMAS = 12
_LARGO_DE_TEXTO = 300
_NOMBRES_DE_TALLA = ("size", "talla")


class TiendaBloqueaError(Exception):
    """La tienda bloqueó, pidió cuenta o mostró un captcha: no se insiste."""


@dataclass(frozen=True, slots=True)
class Listado:
    anuncios: tuple[AnuncioDeFuente, ...]
    completo: bool  # falso: había más páginas de las que se leen


def ruta_de_productos(pagina: int) -> str:
    return f"/products.json?limit={POR_PAGINA}&page={pagina}"


def _pedir(dominio: str, pagina: int, transporte: red.Transporte, resolver: red.Resolver) -> str:
    respuesta = red.obtener(
        f"https://{dominio}{ruta_de_productos(pagina)}",
        transporte=transporte,
        resolver=resolver,
        timeout_s=30.0,
        max_bytes=TAMANO_MAXIMO,
    )
    texto = respuesta.cuerpo.decode("utf-8", errors="replace")
    acceso = permiso.revisar_acceso(respuesta.estado, respuesta.url_final, texto)
    if acceso.resultado is Resultado.EXCLUIDA:
        raise TiendaBloqueaError(acceso.motivo)
    sitio = (urlsplit(respuesta.url_final).hostname or "").removeprefix("www.")
    if acceso.resultado is not Resultado.PERMITIDA or sitio != dominio.removeprefix("www."):
        raise red.ErrorDeRedError("La tienda no entregó su listado de productos")
    return texto


def _productos(texto: str) -> list[Any]:
    try:
        productos = json.loads(texto)["products"]
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise red.ErrorDeRedError("No entendí el listado de la tienda") from error
    if not isinstance(productos, list):
        raise red.ErrorDeRedError("No entendí el listado de la tienda")
    return cast("list[Any]", productos)


def _texto(valor: object) -> str:
    return " ".join(valor.split())[:_LARGO_DE_TEXTO] if isinstance(valor, str) else ""


def _lista(valor: object) -> list[Any]:
    return cast("list[Any]", valor) if isinstance(valor, list) else []


def _mapa(valor: object) -> dict[str, Any]:
    return cast("dict[str, Any]", valor) if isinstance(valor, dict) else {}


def _campo_de_talla(producto: dict[str, Any]) -> str | None:
    """`option1`, `option2` u `option3`, según dónde guarde la talla."""
    for numero, opcion in enumerate(_lista(producto.get("options")), start=1):
        if _texto(_mapa(opcion).get("name")).lower() in _NOMBRES_DE_TALLA:
            return f"option{numero}"
    return None


def _se_entiende(producto: dict[str, Any]) -> bool:
    """Trae todo lo que se usa para armar un anuncio, esté o no disponible."""
    return (
        isinstance(producto.get("id"), int)
        and bool(_texto(producto.get("title")))
        and bool(_texto(producto.get("handle")))
        and any(
            "available" in v and isinstance(v.get("id"), int) and bool(_texto(v.get("price")))
            for v in map(_mapa, _lista(producto.get("variants")))
        )
    )


def _anuncios_de(dominio: str, producto: dict[str, Any]) -> list[AnuncioDeFuente]:
    """Uno por talla disponible, con la más barata de cada una."""
    numero, titulo = producto.get("id"), _texto(producto.get("title"))
    manija = producto.get("handle")
    if not isinstance(numero, int) or not titulo or not isinstance(manija, str) or not manija:
        return []
    etiquetas = producto.get("tags")
    marcado = " ".join(_texto(e) for e in _lista(etiquetas)) or _texto(etiquetas)
    fotos = tuple(
        src
        for foto in _lista(producto.get("images"))
        if isinstance(src := _mapa(foto).get("src"), str) and src.startswith("https://")
    )[:_FOTOS_MAXIMAS]
    campo = _campo_de_talla(producto)
    por_talla: dict[str | None, AnuncioDeFuente] = {}
    for variante in map(_mapa, _lista(producto.get("variants"))):
        if variante.get("available") is not True or not isinstance(variante.get("id"), int):
            continue
        try:
            precio = leer_dolares(_texto(variante.get("price")))
        except ValorInvalidoError:
            continue
        if precio.valor <= 0:
            continue
        talla = _texto(variante.get(campo)) or None if campo else None
        anterior = por_talla.get(talla)
        if anterior is None or precio.valor < anterior.precio.valor:
            por_talla[talla] = AnuncioDeFuente(
                id_externo=f"{numero}:{variante['id']}",
                titulo=titulo,
                url=f"https://{dominio}/products/{quote(manija, safe='')}",
                precio=precio,
                talla=talla,
                condicion=f"{titulo} {marcado}".strip(),
                fotos=fotos,
                marca=_texto(producto.get("vendor")),
            )
    return list(por_talla.values())


def leer_listado(
    dominio: str, *, transporte: red.Transporte, resolver: red.Resolver = red.resolver_real
) -> Listado:
    anuncios: dict[str, AnuncioDeFuente] = {}
    vistos = reconocidos = 0
    completo = False
    for pagina in range(1, PAGINAS_MAXIMAS + 1):
        productos = _productos(_pedir(dominio, pagina, transporte, resolver))
        for producto in map(_mapa, productos):
            vistos += 1
            reconocidos += _se_entiende(producto)
            anuncios.update((a.id_externo, a) for a in _anuncios_de(dominio, producto))
        if len(productos) < POR_PAGINA:
            completo = True
            break
    # Todo agotado es normal; que ningún producto tenga la forma esperada, no.
    if vistos and not reconocidos:
        raise red.ErrorDeRedError("El listado de la tienda cambió de forma")
    return Listado(tuple(anuncios.values()), completo)
