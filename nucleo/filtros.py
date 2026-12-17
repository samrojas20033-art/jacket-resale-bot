"""Qué anuncios sirven: marca, palabras que descartan, talla, tipo de chaqueta y reputación.

- Descartar es solo para lo claro. Lo dudoso (talla o tipo que no se pueden determinar, o datos
  que se contradicen) queda marcado como "revisar".
- Las palabras descartan solo como palabras completas del título, sin mirar mayúsculas ni tildes.
- Si no se puede saber el tipo, se usa el peso más alto entre los tipos habituales de la marca.
- Que sea chaqueta o abrigo lo asegura además la categoría de la búsqueda; el precio de venta
  mínimo y el margen los revisa `nucleo.candidatas`.
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from nucleo.formato import formato_entero, formato_porcentaje
from nucleo.marcas import Catalogo, Marca, normalizar_nombre

CondicionAnuncio = Literal["usada", "nueva_sin_etiquetas", "nueva_con_etiquetas"]
EstadoTalla = Literal["sirve", "no_sirve", "revisar"]


@dataclass(frozen=True, slots=True)
class Anuncio:
    """Lo que se sabe de un anuncio. Del vendedor, solo su reputación."""

    titulo: str
    condicion: CondicionAnuncio
    aspectos: Mapping[str, str] = field(default_factory=dict[str, str])
    descripcion: str = ""
    vendedor_positivas: Decimal | None = None
    vendedor_calificaciones: int | None = None


@dataclass(frozen=True, slots=True)
class ParametrosFiltro:
    palabras_descartadas: tuple[str, ...]
    tallas_aceptadas: tuple[str, ...]
    pesos: Mapping[str, Decimal]
    incluir_nuevas: bool
    reputacion_usadas: Decimal
    calificaciones_usadas: int
    reputacion_nuevas: Decimal
    calificaciones_nuevas: int


# Lo que los vendedores escriben en vez del apóstrofo. Se cambia antes de quitar las tildes.
_APOSTROFOS = str.maketrans(dict.fromkeys("’‘´`ʼ′", "'"))
_SIGLAS = re.compile(r"\b(?:[a-z]\.)+[a-z]\b\.?")  # «u.s.a.»: sus letras no son tallas


def _plano(texto: str) -> str:
    """Minúsculas y sin tildes; los apóstrofos raros quedan rectos."""
    descompuesto = unicodedata.normalize("NFKD", texto.translate(_APOSTROFOS))
    return "".join(c for c in descompuesto.casefold() if not unicodedata.combining(c))


def _contiene(texto_plano: str, frase: str) -> bool:
    """La frase aparece como palabras completas."""
    partes = _plano(frase).split()
    if not partes:
        return False
    patron = r"(?<!\w)" + r"\s+".join(map(re.escape, partes)) + r"(?!\w)"
    return re.search(patron, texto_plano) is not None


def palabra_descartada(titulo: str, palabras: Sequence[str]) -> str | None:
    """La primera palabra de la lista que aparece en el título, o nada."""
    texto = _plano(titulo)
    return next((p for p in palabras if _contiene(texto, p)), None)


# --- Talla --------------------------------------------------------------------------------

_OTRAS_TALLAS = frozenset({"xxs", "xs", "s", "small", "xl", "xxl", "xxxl", "2xl", "3xl", "4xl"})
_LARGAS: tuple[tuple[str, str], ...] = (
    (r"\b(?:xx|2x|extra[\s-]*extra)[\s-]*large\b", "xxl"),
    (r"\b(?:x|extra)[\s-]*large\b", "xl"),
    (r"\b(?:x|extra)[\s-]*small\b", "xs"),
)


@dataclass(frozen=True, slots=True)
class ResultadoTalla:
    estado: EstadoTalla
    talla: str | None = None  # "M" o "L" cuando sirve


@dataclass(frozen=True, slots=True)
class _Lectura:
    buscadas: frozenset[str]  # equivalencias (M, L) que se reconocieron
    otra: bool  # aparece una talla que claramente es otra


def _equivalencias(marca: Marca, talla: str) -> frozenset[str]:
    """Una talla puede valer por las dos (en Barbour, C40 es M y L)."""
    buscada = normalizar_nombre(talla)
    halladas: set[str] = set()
    if buscada in {normalizar_nombre(t) for t in marca.tallas_m}:
        halladas.add("M")
    if buscada in {normalizar_nombre(t) for t in marca.tallas_l}:
        halladas.add("L")
    return frozenset(halladas)


def _acortar(texto: str) -> str:
    texto = _plano(texto)
    for patron, corta in _LARGAS:
        texto = re.sub(patron, corta, texto)
    return texto


def _leer_aspecto(marca: Marca, valor: str) -> _Lectura:
    limpio = _acortar(valor).strip()
    buscadas = marca.equivalencia(limpio)
    if buscadas is not None:
        sin_prefijo = re.sub(r"^(?:size|talla)\s*", "", limpio)
        return _Lectura(_equivalencias(marca, sin_prefijo), False)
    return _Lectura(frozenset(), normalizar_nombre(limpio) in _OTRAS_TALLAS)


def _leer_titulo(marca: Marca, titulo: str) -> _Lectura:
    texto = _SIGLAS.sub(" ", _acortar(titulo))
    buscadas: set[str] = set()
    for talla in (*marca.tallas_m, *marca.tallas_l):
        if talla.isdigit():  # un número suelto solo cuenta si dice que es la talla
            patron = rf"\b(?:size|sz|talla)[\s:.]*{talla}\b"
        else:
            patron = (
                r"(?<![\w'])" + r"\s*".join(map(re.escape, _plano(talla).split())) + r"(?![\w'])"
            )
        if re.search(patron, texto):
            buscadas |= _equivalencias(marca, talla)
    # Sin el apóstrofo en la clase, "Men's" daría una talla S.
    sueltas = set(re.findall(r"[a-z0-9']+", texto))
    return _Lectura(frozenset(buscadas), bool(sueltas & _OTRAS_TALLAS))


def talla_del_anuncio(
    marca: Marca, aspectos: Mapping[str, str], titulo: str, aceptadas: Sequence[str]
) -> ResultadoTalla:
    """Revisa el dato de talla y el título. Si se contradicen o no dicen nada claro, "revisar"."""
    del_titulo = _leer_titulo(marca, titulo)
    valor = aspectos.get("Size", "").strip()
    if valor:
        principal = _leer_aspecto(marca, valor)
        if not principal.buscadas and not principal.otra:
            principal = del_titulo
        elif (principal.otra and del_titulo.buscadas) or (
            principal.buscadas and del_titulo.otra and not del_titulo.buscadas
        ):
            return ResultadoTalla("revisar")
    else:
        principal = del_titulo
    if principal.otra and principal.buscadas:
        return ResultadoTalla("revisar")
    if principal.otra:
        return ResultadoTalla("no_sirve")
    if not principal.buscadas:
        return ResultadoTalla("revisar")
    sirven = sorted(principal.buscadas & set(aceptadas), key=("M", "L").index)
    return ResultadoTalla("sirve", sirven[0]) if sirven else ResultadoTalla("no_sirve")


_NUMERO = r"(\d{2}(?:\.\d)?)"
_UNIDAD = r"\s*(\"|''|”|inches|inch|in\b|cm\b)?"
_AXILA = r"(?:pit[\s-]*(?:to|2)[\s-]*pit|p2p|ptp)"
_MEDIDAS = (
    re.compile(rf"{_AXILA}[\s:=-]*(?:is\s+|approx\.?\s+)?{_NUMERO}{_UNIDAD}"),
    re.compile(rf"{_NUMERO}{_UNIDAD}\s*{_AXILA}"),
)
_LARGO_MAXIMO_TEXTO = 20_000


def medida_axila(texto: str) -> str | None:
    """La medida de axila a axila, si el texto la trae."""
    # El texto viene de afuera: con muchos espacios seguidos el patrón tardaría muchísimo.
    plano = " ".join(_plano(texto).split())[:_LARGO_MAXIMO_TEXTO]
    for patron in _MEDIDAS:
        hallada = patron.search(plano)
        if hallada:
            numero, unidad = hallada.group(1), hallada.group(2)
            en_cm = unidad == "cm" or (unidad is None and Decimal(numero) > 35)
            return f"{numero} {'cm' if en_cm else 'in'}"
    return None


# --- Tipo de chaqueta ---------------------------------------------------------------------

_SENAS: dict[str, tuple[str, ...]] = {
    "encerada": ("wax", "waxed"),
    "acolchada": ("quilted", "quilt", "liddesdale"),
    "cuero": ("leather",),
    "plumas": ("puffer", "down jacket", "down filled", "down coat", "goose down"),
    "parka": ("parka",),
    "tecnica": ("gore-tex", "goretex", "softshell", "shell", "windbreaker", "technical"),
    "gabardina": ("gabardine", "trench"),
    "lana": ("wool",),
}
_NOMBRES_DE_TIPO = {"tecnica": "técnica"}  # la clave va sin tilde en config.yaml y en la base


def nombre_de_tipo(tipo: str) -> str:
    """El tipo de chaqueta como se escribe en pantalla."""
    return _NOMBRES_DE_TIPO.get(tipo, tipo)


_ASPECTOS_DE_TIPO = ("Style", "Outer Shell Material", "Material", "Insulation Material",
                     "Fill Material", "Type")  # fmt: skip
_ADORNOS = re.compile(r"\bleather[\s-]+(?:collar|trim|patch|trimmed)\w*")


@dataclass(frozen=True, slots=True)
class ResultadoTipo:
    tipo: str
    libras: Decimal
    revisar: bool


def _tipos_en(textos: Sequence[str]) -> set[str]:
    halladas: set[str] = set()
    for texto in textos:
        plano = _ADORNOS.sub(" ", _plano(texto))
        for tipo, senas in _SENAS.items():
            if any(_contiene(plano, s) for s in senas):
                halladas.add(tipo)
    if "parka" in halladas:  # una parka de plumas es una parka
        halladas.discard("plumas")
    return halladas


def tipo_de_chaqueta(
    marca: Marca, aspectos: Mapping[str, str], titulo: str, pesos: Mapping[str, Decimal]
) -> ResultadoTipo:
    """El tipo según los datos del anuncio y, si no dicen, el título."""
    datos = [aspectos[a] for a in _ASPECTOS_DE_TIPO if a in aspectos]
    if aspectos.get("Insulation Material", "").strip().casefold() == "down":
        datos.append("puffer")
    halladas = _tipos_en(datos) or _tipos_en((titulo,))
    halladas &= set(pesos)
    candidatas = halladas or (set(marca.tipos) & set(pesos)) or set(pesos)
    tipo = max(sorted(candidatas), key=lambda t: pesos[t])
    return ResultadoTipo(tipo, pesos[tipo], len(halladas) != 1)


# --- Todo junto ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ResultadoFiltro:
    descartes: tuple[str, ...]  # motivos; vacío = sirve
    revisar: tuple[str, ...]
    marca: str | None = None
    talla: str | None = None
    tipo: str | None = None
    libras: Decimal | None = None
    medida_axila: str | None = None

    @property
    def sirve(self) -> bool:
        return not self.descartes


def marca_del_anuncio(anuncio: Anuncio, catalogo: Catalogo) -> tuple[Marca | None, bool]:
    """(marca de la lista, si salió del título)."""
    # Una marca sin letras ni números («-») es como no traer marca.
    buscada = normalizar_nombre(anuncio.aspectos.get("Brand", ""))
    if buscada:
        for marca in catalogo.marcas:
            if buscada in {
                normalizar_nombre(marca.nombre),
                normalizar_nombre(marca.nombre_ebay or ""),
            }:
                return marca, False
        return None, False
    palabras = [normalizar_nombre(p) for p in anuncio.titulo.split()]
    seguidas = {"".join(palabras[i:j]) for i in range(len(palabras)) for j in range(i + 1, i + 4)}
    halladas = [m for m in catalogo.marcas if normalizar_nombre(m.nombre) in seguidas]
    return (halladas[0], True) if len(halladas) == 1 else (None, True)


def falla_de_reputacion(anuncio: Anuncio, parametros: ParametrosFiltro) -> str | None:
    usada = anuncio.condicion == "usada"
    minimo = parametros.reputacion_usadas if usada else parametros.reputacion_nuevas
    cuantas = parametros.calificaciones_usadas if usada else parametros.calificaciones_nuevas
    positivas, calificaciones = anuncio.vendedor_positivas, anuncio.vendedor_calificaciones
    if positivas is None or calificaciones is None:
        return "no se conoce la reputación del vendedor"
    if positivas < minimo or calificaciones < cuantas:
        porcentaje = formato_porcentaje(positivas / 100)
        cuantas_tiene = formato_entero(calificaciones)
        return f"reputación del vendedor baja ({porcentaje} con {cuantas_tiene} calificaciones)"
    return None


def filtrar(anuncio: Anuncio, catalogo: Catalogo, parametros: ParametrosFiltro) -> ResultadoFiltro:
    """Aplica todos los filtros y junta los motivos."""
    descartes: list[str] = []
    revisar: list[str] = []
    palabra = palabra_descartada(anuncio.titulo, parametros.palabras_descartadas)
    if palabra is not None:
        descartes.append(f"el título dice «{palabra}»")
    if anuncio.condicion != "usada" and not parametros.incluir_nuevas:
        descartes.append("es nueva y las nuevas están apagadas")
    reputacion = falla_de_reputacion(anuncio, parametros)
    if reputacion is not None:
        descartes.append(reputacion)

    marca, del_titulo = marca_del_anuncio(anuncio, catalogo)
    if marca is None:
        descartes.append("la marca no está en tu lista")
        return ResultadoFiltro(tuple(descartes), ())
    if del_titulo:
        revisar.append("la marca solo aparece en el título")
    talla = talla_del_anuncio(marca, anuncio.aspectos, anuncio.titulo, parametros.tallas_aceptadas)
    if talla.estado == "no_sirve":
        descartes.append("la talla no es de las que buscas")
    elif talla.estado == "revisar":
        revisar.append("no pude confirmar la talla")
    tipo = tipo_de_chaqueta(marca, anuncio.aspectos, anuncio.titulo, parametros.pesos)
    if tipo.revisar:
        revisar.append("no pude confirmar el tipo de chaqueta (uso el peso más alto)")
    return ResultadoFiltro(
        descartes=tuple(descartes),
        revisar=tuple(revisar),
        marca=marca.nombre,
        talla=talla.talla,
        tipo=tipo.tipo,
        libras=tipo.libras,
        medida_axila=medida_axila(f"{anuncio.titulo}\n{anuncio.descripcion}"),
    )
