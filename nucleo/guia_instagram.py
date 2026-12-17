"""Guía de puesta en marcha de la cuenta de Instagram (Fase 5, paso E3): los pasos y los textos
para crear la cuenta de la tienda, pasarla a profesional, escribir la biografía y armar las
historias destacadas. Eso lo hace el usuario en Instagram; el bot solo da los pasos y los textos.
Puro: sin base de datos, sin imágenes y sin llamadas a Instagram.
"""

from dataclasses import dataclass

from nucleo.ritmo_instagram import RECOMENDACION
from nucleo.textos_redes import limpiar, whatsapp_limpio

MAXIMO_BIOGRAFIA = 150  # lo que admite Instagram
MAXIMO_NOMBRE = 64
MAXIMO_DESTACADA = 15  # más largo, Instagram lo corta debajo del círculo
_CATEGORIA = "Tienda de ropa"
_PREFIJO_COLOMBIA = "57"


@dataclass(frozen=True, slots=True)
class TextoParaCopiar:
    etiqueta: str
    texto: str


@dataclass(frozen=True, slots=True)
class Paso:
    titulo: str
    instrucciones: tuple[str, ...]
    textos: tuple[TextoParaCopiar, ...] = ()


@dataclass(frozen=True, slots=True)
class Destacada:
    nombre: str
    que_lleva: str


DESTACADAS: tuple[Destacada, ...] = (
    Destacada(
        "Disponibles", "Las chaquetas que tienes ahora: la historia «Nueva llegada» de cada una."
    ),
    Destacada("Vendidas", "Las historias «Vendida»: muestran que la tienda se mueve."),
    Destacada("Cómo comprar", "La imagen «Cómo comprar» del kit (pagos, entrega, cambios)."),
    Destacada(
        "Encargos", "«Te consigo la tuya»: cómo pedir una chaqueta que no está en la tienda."
    ),
    Destacada(
        "Clientes", "Reseñas que el cliente autorizó publicar. Déjala para cuando las tengas."
    ),
)


def enlace_de_whatsapp(whatsapp: str | None) -> str | None:
    """`https://wa.me/57…` para un celular colombiano de 10 cifras o un número con «+»; si no se
    sabe con seguridad cuál es el código del país, no se inventa el enlace."""
    numero = whatsapp_limpio(whatsapp)
    if not numero:
        return None
    cifras = "".join(c for c in numero if c.isdigit())
    if numero.startswith("+") and 8 <= len(cifras) <= 15:
        return f"https://wa.me/{cifras}"
    if len(cifras) == 10 and cifras.startswith("3"):
        return f"https://wa.me/{_PREFIJO_COLOMBIA}{cifras}"
    return None


def nombre_de_la_cuenta(nombre_de_la_pagina: str) -> str:
    """El campo «Nombre» de Instagram (el que sale en las búsquedas)."""
    nombre = limpiar(nombre_de_la_pagina, 30) or "Tienda"
    return limpiar(f"{nombre} | Chaquetas de alta gama", MAXIMO_NOMBRE) or nombre


def biografia(whatsapp: str | None) -> str:
    """La biografía (máximo 150 letras). El número va dentro solo si cabe; el enlace de WhatsApp
    va aparte, en el campo «Enlaces»."""
    numero = whatsapp_limpio(whatsapp)
    ultima = f"Escríbeme al {numero}" if numero else "Escríbeme por mensaje"
    lineas = [
        "Chaquetas de alta gama, originales",
        "Segunda mano seleccionada · Bogotá",
        ultima,
    ]
    texto = "\n".join(lineas)
    if len(texto) > MAXIMO_BIOGRAFIA:
        texto = "\n".join([*lineas[:2], "Escríbeme por mensaje"])
    return texto


def pasos(nombre_de_la_pagina: str, usuario: str, whatsapp: str | None) -> list[Paso]:
    nombre = limpiar(nombre_de_la_pagina, 40) or "la tienda"
    arroba = f"@{usuario}" if usuario else "(aún sin usuario)"
    enlace = enlace_de_whatsapp(whatsapp)
    textos_enlace = (TextoParaCopiar("Enlace de WhatsApp", enlace),) if enlace else ()
    sin_enlace = (
        ()
        if enlace
        else (
            "Para el enlace de WhatsApp, escribe tu número en Configuración (con «+57» al "
            "inicio si es de Colombia) y vuelve a esta guía: aquí te dejo el enlace listo.",
        )
    )
    return [
        Paso(
            "1. Crear la cuenta nueva de la tienda",
            (
                "Debe ser una cuenta aparte de tu cuenta personal; en la misma app puedes "
                "tener las dos.",
                "Usa un correo propio de la tienda (no el de tu cuenta personal).",
                f"Nombre de usuario: tu elección fue «{nombre}»; Instagram dice en el momento "
                "si está libre. Si no, prueba con un punto o un guion bajo al final "
                "(por ejemplo con «.co»). Cuando lo tengas, escríbelo en Configuración.",
                f"Usuario guardado hoy: {arroba}.",
            ),
        ),
        Paso(
            "2. Pasarla a cuenta profesional (empresa)",
            (
                "En tu perfil abre el menú (las tres rayas) y entra a «Configuración y "
                "actividad». Busca «Tipo de cuenta y herramientas» y pulsa «Cambiar a cuenta "
                "profesional». Los nombres pueden variar un poco según la versión de la app.",
                "Elige el tipo «Empresa» (no «Creador»).",
                f"En la categoría escribe «{_CATEGORIA}» y elígela en la lista.",
                "Si te ofrece conectar una Página de Facebook, puedes saltarlo.",
            ),
            (TextoParaCopiar("Categoría", _CATEGORIA),),
        ),
        Paso(
            "3. Foto de perfil y nombre",
            (
                f"Foto de perfil: el logo de «{nombre}» (cuadrado; Instagram lo recorta en "
                "círculo, deja aire en los bordes).",
                "En «Editar perfil», el campo «Nombre» es el que sale en las búsquedas.",
            ),
            (TextoParaCopiar("Nombre", nombre_de_la_cuenta(nombre)),),
        ),
        Paso(
            "4. Biografía y enlace a tu WhatsApp",
            (
                "En «Editar perfil» pega la biografía (cabe en las 150 letras que admite "
                "Instagram).",
                "En «Enlaces» agrega el enlace de WhatsApp: quien lo toca abre un chat contigo.",
                *sin_enlace,
            ),
            (TextoParaCopiar("Biografía", biografia(whatsapp)), *textos_enlace),
        ),
        Paso(
            "5. Historias destacadas",
            (
                "Son los círculos que quedan fijos bajo la biografía. Una destacada se arma "
                "con historias que ya publicaste: primero sube la historia, luego en tu perfil "
                "pulsa «Nueva» (el círculo con el +) y elige esas historias.",
                "Crea estas cinco, con estos nombres (cortos, para que se lean completos):",
                *(f"«{d.nombre}»: {d.que_lleva}" for d in DESTACADAS),
                "«Cómo comprar» ya la puedes crear: «Publicaciones» → Instagram → «Preparar el "
                "kit (.zip)» trae la imagen y el texto. Las demás se llenan con las primeras "
                "chaquetas.",
                "Como portada de cada círculo usa un color de la marca para que se vean parejos.",
            ),
            tuple(TextoParaCopiar(f"Destacada {d.nombre}", d.nombre) for d in DESTACADAS),
        ),
        Paso(
            "6. Las primeras semanas, con calma",
            (RECOMENDACION,),
        ),
    ]
