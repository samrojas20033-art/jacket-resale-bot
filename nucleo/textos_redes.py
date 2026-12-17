"""Texto de las publicaciones de Facebook (Fase 5).

Solo usa lo que el bot sabe de la chaqueta (marca, modelo, tipo, talla, condición y medidas) y lo
que tú escribes. Nunca el título del anuncio de eBay: es texto de otra persona. No inventa
detalles de la prenda: lo que no se sabe, no se escribe. El resultado es texto plano que tú
puedes editar; al mostrarlo en pantalla se escapa.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from nucleo.dinero import Pesos
from nucleo.filtros import nombre_de_tipo
from nucleo.formato import formato_pesos, formato_un_decimal

_MAXIMO_POR_CAMPO = 60
_MAXIMO_POR_LINEA = 200  # un detalle o la entrega: una frase
_MAXIMO_WHATSAPP = 30
_ESPACIOS = re.compile(r"\s+")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

_CONDICIONES = {
    "usada": "Usada, en excelente estado",
    "nueva": "Nueva",
    "nueva_sin_etiquetas": "Nueva, sin etiquetas",
    "nueva_con_etiquetas": "Nueva, con etiquetas",
}


@dataclass(frozen=True, slots=True)
class Medidas:
    """En centímetros; lo que no se midió va vacío."""

    axila: Decimal | None = None
    largo: Decimal | None = None
    manga: Decimal | None = None


@dataclass(frozen=True, slots=True)
class DatosDelTexto:
    marca: str
    precio: Pesos | None  # sin precio sugerido, el texto pide escribirlo
    modelo: str | None = None
    tipo: str | None = None
    talla: str | None = None
    condicion: str | None = None
    medidas: Medidas = Medidas()
    detalles: tuple[str, ...] = ()
    whatsapp: str | None = None
    entrega: str | None = None
    hashtags: tuple[str, ...] = ()  # de la marca y generales, ya en orden y sin repetir
    invitacion: str | None = None  # frase final de Instagram; «{whatsapp}» pone el número
    precio_en_tienda: Pesos | None = None  # referencia opcional: la chaqueta nueva en tienda


def limpiar(texto: str | None, maximo: int = _MAXIMO_POR_CAMPO) -> str | None:
    """Una línea sin caracteres de control ni espacios de más y de largo razonable."""
    if texto is None:
        return None
    una_linea = _ESPACIOS.sub(" ", _CONTROL.sub(" ", texto)).strip()
    return una_linea[:maximo].strip() or None


def _titulo(datos: DatosDelTexto) -> str:
    partes = [limpiar(datos.marca), limpiar(datos.modelo)]
    tipo = limpiar(datos.tipo)
    if tipo is not None:
        partes.append(nombre_de_tipo(tipo))
    return " ".join(p for p in partes if p)


def piezas_de_medidas(medidas: Medidas) -> list[str]:
    """«axila a axila 58 cm», «largo 72 cm»…: solo lo que se midió."""
    return [
        f"{nombre} {formato_un_decimal(valor)} cm"
        for nombre, valor in (
            ("axila a axila", medidas.axila),
            ("largo", medidas.largo),
            ("manga", medidas.manga),
        )
        if valor is not None
    ]


def _medidas(medidas: Medidas) -> str | None:
    piezas = piezas_de_medidas(medidas)
    return None if not piezas else "Medidas: " + " · ".join(piezas)


def nombre_de_la_prenda(datos: DatosDelTexto) -> str:
    """«Barbour Beaufort Encerada»: marca, modelo y tipo, lo que se sepa."""
    return _titulo(datos)


def condicion_legible(condicion: str | None) -> str | None:
    return _CONDICIONES.get(condicion or "")


def _whatsapp(numero: str | None) -> str | None:
    """El número tal como lo escribiste, sin caracteres raros."""
    return limpiar(numero, _MAXIMO_WHATSAPP)


def whatsapp_limpio(numero: str | None) -> str | None:
    return _whatsapp(numero)


def _linea_de_precio(precio: Pesos | None) -> str:
    texto = "(escribe el precio)" if precio is None else formato_pesos(precio)
    return f"Precio: {texto}"


def cambiar_precio(texto: str, antes: Pesos | None, ahora: Pesos | None) -> str:
    """Pone el precio nuevo solo si la línea sigue como la escribió el bot. Si la editaste, no se
    toca: lo escrito por ti manda."""
    vieja = _linea_de_precio(antes)
    lineas = texto.split("\n")
    if lineas.count(vieja) != 1:
        return texto
    lineas[lineas.index(vieja)] = _linea_de_precio(ahora)
    return "\n".join(lineas)


_PREFIJO_EN_TIENDA = "Nueva en tienda: "


def _linea_en_tienda(precio: Pesos) -> str:
    return f"{_PREFIJO_EN_TIENDA}{formato_pesos(precio)}"


def cambiar_precio_en_tienda(texto: str, antes: Pesos | None, ahora: Pesos | None) -> str:
    """Pone, cambia o quita la línea «Nueva en tienda» del texto de Instagram. Solo si el texto
    sigue como lo escribió el bot: una línea que escribiste o editaste tú no se toca."""
    lineas = texto.split("\n")
    if antes is not None:
        vieja = _linea_en_tienda(antes)
        if lineas.count(vieja) != 1:
            return texto
        lugar = lineas.index(vieja)
        if ahora is None:
            del lineas[lugar]
        else:
            lineas[lugar] = _linea_en_tienda(ahora)
        return "\n".join(lineas)
    if ahora is None or any(linea.startswith(_PREFIJO_EN_TIENDA) for linea in lineas):
        return texto
    sitios = [i for i, linea in enumerate(lineas) if linea.startswith("Precio: ")]
    if len(sitios) != 1:
        return texto
    lineas.insert(sitios[0] + 1, _linea_en_tienda(ahora))
    return "\n".join(lineas)


def texto_facebook(datos: DatosDelTexto) -> str:
    """El texto para pegar en Marketplace, un grupo o tu perfil."""
    talla = limpiar(datos.talla)
    lineas: list[str] = [_titulo(datos) + (f" · talla {talla}" if talla else "")]
    condicion = _CONDICIONES.get(datos.condicion or "")
    if condicion is not None:
        lineas.append(f"Condición: {condicion}")
    medidas = _medidas(datos.medidas)
    if medidas is not None:
        lineas.append(medidas)
    detalles = [d for d in (limpiar(x, _MAXIMO_POR_LINEA) for x in datos.detalles) if d]
    if detalles:
        lineas.extend(f"• {d}" for d in detalles)
    lineas.append("")
    lineas.append(_linea_de_precio(datos.precio))
    entrega = limpiar(datos.entrega, _MAXIMO_POR_LINEA)
    if entrega is not None:
        lineas.append(f"Entrega: {entrega}")
    numero = _whatsapp(datos.whatsapp)
    if numero is not None:
        lineas.append(f"Escríbeme por WhatsApp al {numero} para verla o separarla.")
    else:
        lineas.append("Escríbeme por mensaje para verla o separarla.")
    return "\n".join(lineas)


MAXIMO_INSTAGRAM = 2200  # letras que admite el texto de una publicación de Instagram
MAXIMO_HASHTAGS = 30


def _invitacion(datos: DatosDelTexto) -> str:
    numero = _whatsapp(datos.whatsapp)
    frase = limpiar(datos.invitacion, _MAXIMO_POR_LINEA)
    if frase is None or ("{whatsapp}" in frase and numero is None):
        return "Escríbeme por mensaje para verla o separarla."
    return frase.replace("{whatsapp}", numero or "")


def hashtags_de(general: tuple[str, ...], marca: tuple[str, ...]) -> tuple[str, ...]:
    """Los de la marca y luego los generales; sin repetir (da igual mayúsculas), hasta 30."""
    vistos: set[str] = set()
    salida: list[str] = []
    for hashtag in (*marca, *general):
        clave = hashtag.casefold()
        if clave in vistos:
            continue
        vistos.add(clave)
        salida.append(hashtag)
    return tuple(salida[:MAXIMO_HASHTAGS])


def texto_instagram(datos: DatosDelTexto) -> str:
    """El texto de la publicación de Instagram: lo mismo que Facebook, con la referencia de la
    chaqueta nueva (si la sabes), tu frase final y los hashtags. Lleva la línea «Precio:» igual
    que el de Facebook, para que una rebaja la cambie igual."""
    talla = limpiar(datos.talla)
    lineas: list[str] = [_titulo(datos) + (f" · talla {talla}" if talla else "")]
    condicion = _CONDICIONES.get(datos.condicion or "")
    if condicion is not None:
        lineas.append(f"Condición: {condicion}")
    medidas = _medidas(datos.medidas)
    if medidas is not None:
        lineas.append(medidas)
    detalles = [d for d in (limpiar(x, _MAXIMO_POR_LINEA) for x in datos.detalles) if d]
    if detalles:
        lineas.extend(f"• {d}" for d in detalles)
    lineas.append("")
    lineas.append(_linea_de_precio(datos.precio))
    if datos.precio_en_tienda is not None:
        lineas.append(f"Nueva en tienda: {formato_pesos(datos.precio_en_tienda)}")
    entrega = limpiar(datos.entrega, _MAXIMO_POR_LINEA)
    if entrega is not None:
        lineas.append(f"Entrega: {entrega}")
    lineas.append(_invitacion(datos))
    etiquetas = [h for h in (limpiar(x, 60) for x in datos.hashtags[:MAXIMO_HASHTAGS]) if h]
    if etiquetas:
        lineas.append("")
        lineas.append(" ".join(etiquetas))
    return "\n".join(lineas)
