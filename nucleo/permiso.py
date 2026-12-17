"""Las reglas para saber si una tienda se puede leer: robots.txt, términos, cuenta y bloqueos.

Ante la duda no se lee: lo que no es claro se le pregunta al usuario. Todo lo que llega del sitio
es texto de afuera: quien muestre un fragmento debe escaparlo.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from html.parser import HTMLParser
from urllib.parse import urlsplit

AGENTE_PROPIO = "barbourbot"
# Con menos letras no son unos términos: la página se arma con el navegador o no es esa.
LARGO_MINIMO_TERMINOS = 1000
LARGO_DE_EVIDENCIA = 400
_ANTES, _DESPUES = 1200, 300  # una lista de prohibiciones trae el «no puede» muy arriba

_AUTOMATICO = re.compile(
    r"\b(robots?|bots?|spiders?|scrap(?:e|es|ed|er|ers|ing)|crawl(?:s|ed|er|ers|ing)?|"
    # «data gathering practices» es hablar de privacidad, no de leer el sitio.
    r"data[- ]?mining|data (?:extraction|gathering|harvesting)(?! (?:practices|polic(?:y|ies)))|"
    r"automat(?:ed|ic) (?:means|system|systems|software|process|processes|tool|tools|"
    r"query|queries|access|device|devices|program|programs|script|scripts|data|"
    r"method|methods|technology|technologies|manner|or non-human means|"
    r"or manual process(?:es)?)|"
    r"data[- ]?mine|web[- ]harvesting|harvest(?:ing)? (?:information|data|content)|"
    r"extract(?:ing)? (?:data|content|information)|harvest or collect|"
    r"systematically (?:retrieve|collect|download)|"
    r"(?:access|collect|copy|monitor)\w*[^.]{0,60}?automatically)\b",
    re.IGNORECASE,
)
# Suelta, la palabra puede ser inocente («se renueva automáticamente»): se pregunta.
_QUIZA_AUTOMATICO = re.compile(r"\bautomat(?:ed|ically)\b", re.IGNORECASE)
_PROHIBE = re.compile(
    r"\b(prohibit\w*|forbid\w*|may not|must not|shall not|will not|can ?not|do not|"
    r"agree(?:s)? not|not (?:to )?(?:be )?(?:permitted|allowed|authori[sz]ed)|"
    r"does not (?:include|permit|allow|authori[sz]e)|"
    r"without[^.]{0,60}?(?:permission|consent|authori[sz]ation)|"
    r"no (?:robot|spider|scraper|automated))\b",
    re.IGNORECASE,
)
# El bot lee para un negocio: unos términos de «solo uso personal» no se dan por buenos.
_SOLO_PERSONAL = re.compile(
    r"\bnon[- ]?(?:commercial|business)\b|\bpersonal use\b|\bcommercial (?:use|purposes?)\b",
    re.IGNORECASE,
)
_RETOS = (
    "cf-chl",
    "challenge-platform",
    "just a moment...",
    "px-captcha",
    "g-recaptcha",
    "h-captcha",
    "are you a human",
    "verify you are human",
    "access denied",
)
_ESPERA = re.compile(r"^\s*crawl-delay\s*:\s*(\d+)", re.IGNORECASE | re.MULTILINE)
ESPERA_MAXIMA_S = 5  # lo que el bot deja entre solicitudes (`integraciones.tienda`)
_PAGINAS_DE_CUENTA = re.compile(r"/(account/login|login|signin|sign-in|password)(/|$)")


class Resultado(StrEnum):
    PERMITIDA = "permitida"  # pasa las revisiones; falta que el usuario la apruebe
    EXCLUIDA = "excluida"
    DUDOSA = "dudosa"  # no es claro: decide el usuario
    SIN_VERIFICAR = "sin_verificar"  # no se pudo preguntar: no se lee


@dataclass(frozen=True, slots=True)
class Hallazgo:
    resultado: Resultado
    motivo: str
    fragmento: str = ""


def _recorte(texto: str) -> str:
    limpio = "".join(c for c in texto if c.isprintable() or c.isspace())
    return " ".join(limpio.split())[:LARGO_DE_EVIDENCIA]


# --- robots.txt -------------------------------------------------------------------------------


def _reglas_para(texto: str, agente: str) -> list[tuple[bool, str]]:
    """Las reglas (permite, patrón) de todos los grupos de ese agente."""
    reglas: list[tuple[bool, str]] = []
    agentes: list[str] = []
    en_reglas = False
    # Con la marca invisible del comienzo (BOM) no se reconocería el primer grupo.
    for linea in texto.removeprefix("﻿").splitlines():
        limpia = linea.split("#", 1)[0].strip()
        clave, separador, valor = limpia.partition(":")
        if not separador:
            continue
        clave, valor = clave.strip().lower(), valor.strip()
        if clave == "user-agent":
            if en_reglas:
                agentes, en_reglas = [], False
            agentes.append(valor.lower())
        elif clave in ("allow", "disallow"):
            en_reglas = True
            if agente in agentes and valor:
                reglas.append((clave == "allow", valor))
    return reglas


def _coincide(patron: str, ruta: str) -> bool:
    """`*` es cualquier cosa y `$` el final. Sin expresiones regulares: el patrón es de afuera."""
    hasta_el_final = patron.endswith("$")
    partes = patron.removesuffix("$").split("*")
    if not ruta.startswith(partes[0]):
        return False
    posicion = len(partes[0])
    for numero, parte in enumerate(partes[1:], start=1):
        if hasta_el_final and numero == len(partes) - 1:
            return ruta.endswith(parte) and len(ruta) - len(parte) >= posicion
        hallado = ruta.find(parte, posicion)
        if hallado < 0:
            return False
        posicion = hallado + len(parte)
    return not hasta_el_final or posicion == len(ruta)


def _permite(reglas: Sequence[tuple[bool, str]], ruta: str) -> tuple[bool, str]:
    """Manda la regla más larga; en un empate, la que permite."""
    aplican = [
        (len(patron), permite, patron) for permite, patron in reglas if _coincide(patron, ruta)
    ]
    if not aplican:
        return True, ""
    _, permite, patron = max(aplican)
    return permite, patron


def regla_que_prohibe(robots: str, ruta: str) -> str | None:
    """El patrón que no deja leer `ruta` a `User-agent: *` o a este programa; nada si se puede."""
    for agente in ("*", AGENTE_PROPIO):
        permite, patron = _permite(_reglas_para(robots, agente), ruta)
        if not permite:
            return patron
    return None


def es_un_reto(cuerpo: str) -> bool:
    """Una página de captcha o de bloqueo."""
    inicio = cuerpo.removeprefix("﻿").lstrip()[:20_000].lower()
    return inicio.startswith("<") and any(reto in inicio for reto in _RETOS)


def revisar_robots(robots: str, rutas: Sequence[str]) -> Hallazgo:
    if es_un_reto(robots):
        return Hallazgo(Resultado.EXCLUIDA, "Muestra un captcha o un bloqueo.")
    if robots.removeprefix("﻿").lstrip().startswith("<"):
        return Hallazgo(Resultado.DUDOSA, "Su robots.txt es una página web, no el archivo.")
    for ruta in rutas:
        patron = regla_que_prohibe(robots, ruta)
        if patron is not None:
            return Hallazgo(
                Resultado.EXCLUIDA,
                "Su robots.txt no deja leer los productos a programas.",
                _recorte(f"Disallow: {patron}"),
            )
    # Sin distinguir a qué programa se lo pide: ante la duda, no se lee.
    esperas = [int(segundos) for segundos in _ESPERA.findall(robots)]
    if esperas and max(esperas) > ESPERA_MAXIMA_S:
        return Hallazgo(
            Resultado.EXCLUIDA,
            "Pide más tiempo entre solicitudes del que el bot deja.",
            f"Crawl-delay: {max(esperas)}",
        )
    comentarios = " ".join(linea.split("#", 1)[1] for linea in robots.splitlines() if "#" in linea)
    mencion = _AUTOMATICO.search(comentarios)
    if mencion is not None:
        inicio = max(mencion.start() - 100, 0)
        return Hallazgo(
            Resultado.DUDOSA,
            "Su robots.txt trae un aviso escrito para programas.",
            _recorte(comentarios[inicio:]),
        )
    return Hallazgo(Resultado.PERMITIDA, "Su robots.txt deja leer los productos.")


# --- Términos de uso --------------------------------------------------------------------------


class _SoloTexto(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.partes: list[str] = []
        self._oculto = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._oculto += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._oculto:
            self._oculto -= 1

    def handle_data(self, data: str) -> None:
        if not self._oculto:
            self.partes.append(data)


def texto_de_pagina(pagina: str) -> str:
    lector = _SoloTexto()
    lector.feed(pagina)
    lector.close()
    return " ".join(" ".join(lector.partes).split())


def revisar_terminos(texto: str) -> Hallazgo:
    """`texto` ya sin etiquetas (`texto_de_pagina`) o pegado a mano."""
    plano = " ".join(texto.split())
    primera_mencion: re.Match[str] | None = None
    for mencion in _AUTOMATICO.finditer(plano):
        primera_mencion = primera_mencion or mencion
        desde = max(mencion.start() - _ANTES, 0)
        if _PROHIBE.search(plano, desde, mencion.end() + _DESPUES):
            return Hallazgo(
                Resultado.EXCLUIDA,
                "Sus términos prohíben leer el sitio con programas.",
                _recorte(plano[max(mencion.start() - 200, 0) :]),
            )
    if primera_mencion is not None:
        return Hallazgo(
            Resultado.DUDOSA,
            "Sus términos hablan de programas, pero no es claro si los prohíben.",
            _recorte(plano[max(primera_mencion.start() - 200, 0) :]),
        )
    quiza = _QUIZA_AUTOMATICO.search(plano)
    if quiza is not None:
        return Hallazgo(
            Resultado.DUDOSA,
            "Sus términos hablan de algo automático: hay que leerlo.",
            _recorte(plano[max(quiza.start() - 200, 0) :]),
        )
    personal = _SOLO_PERSONAL.search(plano)
    if personal is not None:
        return Hallazgo(
            Resultado.DUDOSA,
            "Sus términos hablan de uso personal o no comercial, y tu uso es para un negocio.",
            _recorte(plano[max(personal.start() - 200, 0) :]),
        )
    if len(plano) < LARGO_MINIMO_TERMINOS:
        return Hallazgo(Resultado.DUDOSA, "No pude leer sus términos completos.")
    return Hallazgo(Resultado.PERMITIDA, "Sus términos no mencionan robots ni programas.")


# --- Cuenta y bloqueos ------------------------------------------------------------------------


def revisar_acceso(estado: int, url_final: str, cuerpo: str) -> Hallazgo:
    """Lo que respondió una página de productos."""
    if _PAGINAS_DE_CUENTA.search(urlsplit(url_final).path.lower()) or estado == 401:
        return Hallazgo(Resultado.EXCLUIDA, "Pide iniciar sesión para ver los productos.")
    if estado in (403, 429):
        return Hallazgo(Resultado.EXCLUIDA, f"Bloqueó al programa (respuesta {estado}).")
    inicio = cuerpo.lstrip()[:20_000].lower()
    if inicio.startswith("<") and any(reto in inicio for reto in _RETOS):
        return Hallazgo(Resultado.EXCLUIDA, "Muestra un captcha o un bloqueo.")
    if estado >= 500:
        return Hallazgo(Resultado.SIN_VERIFICAR, f"El sitio falló (respuesta {estado}).")
    if estado != 200 or not inicio.startswith("{") or '"products"' not in inicio:
        return Hallazgo(Resultado.DUDOSA, "No tiene el listado público de productos esperado.")
    return Hallazgo(Resultado.PERMITIDA, "El listado de productos se ve sin cuenta ni bloqueos.")
