"""Precio de referencia: la mediana por tipo de chaqueta y condición (nueva o usada).

Solo entran anuncios parecidos: de la marca, sin palabras que descartan y con un tipo claro
(los dudosos ensuciarían la mediana del tipo más pesado). No se mira talla ni reputación.
"""

from collections.abc import Iterable

from nucleo.dinero import CentavosUSD
from nucleo.filtros import (
    Anuncio,
    CondicionAnuncio,
    ParametrosFiltro,
    marca_del_anuncio,
    palabra_descartada,
    tipo_de_chaqueta,
)
from nucleo.marcas import Catalogo, Condicion, Marca, Referencia

CondicionVista = CondicionAnuncio | Condicion


def grupo_de(condicion: CondicionVista) -> Condicion:
    return "usada" if condicion == "usada" else "nueva"


def calcular_referencias(
    marca: Marca,
    anuncios: Iterable[tuple[Anuncio, CentavosUSD]],
    catalogo: Catalogo,
    parametros: ParametrosFiltro,
) -> dict[tuple[str, Condicion], Referencia]:
    """(tipo, grupo) -> mediana del precio del artículo, sin envío."""
    precios: dict[tuple[str, Condicion], list[CentavosUSD]] = {}
    for anuncio, precio in anuncios:
        if precio.valor <= 0:
            continue
        if palabra_descartada(anuncio.titulo, parametros.palabras_descartadas) is not None:
            continue
        hallada, _ = marca_del_anuncio(anuncio, catalogo)
        if hallada is None or hallada.nombre != marca.nombre:
            continue
        tipo = tipo_de_chaqueta(marca, anuncio.aspectos, anuncio.titulo, parametros.pesos)
        if tipo.revisar:
            continue
        precios.setdefault((tipo.tipo, grupo_de(anuncio.condicion)), []).append(precio)
    return {clave: Referencia.de(lista) for clave, lista in precios.items()}
