"""«Cómo comprar» para la historia destacada de Instagram (Fase 5, paso D4): el texto y los
puntos de la imagen, con las respuestas de la pregunta 13 y `docs/politica_ventas.md` (borrador
pendiente de revisión de un abogado). Puro: sin base de datos ni imágenes.
"""

from dataclasses import dataclass

from nucleo.textos_redes import limpiar, whatsapp_limpio


@dataclass(frozen=True, slots=True)
class PoliticaDeCompra:
    pagos: str = "Transferencia por llave o Nequi"
    garantia_de_autenticidad: bool = True  # el usuario la pidió (pregunta 13)
    encargos: bool = True
    anticipo_encargos_pct: int = 50


DE_FABRICA = PoliticaDeCompra()


@dataclass(frozen=True, slots=True)
class Punto:
    titulo: str
    detalle: str  # una frase corta, apta para la imagen


def puntos(politica: PoliticaDeCompra = DE_FABRICA) -> list[Punto]:
    lista = [
        Punto("Pago", limpiar(politica.pagos, 120) or "Te lo confirmo por WhatsApp"),
        Punto(
            "Entrega",
            "Recogida en Bogotá: la ves y te la pruebas antes de pagar. "
            "También envío contraentrega, con el envío a cargo del comprador.",
        ),
        Punto(
            "Cambios",
            "Si la recoges y te la pruebas, no hay cambios ni devoluciones. "
            "En compras a distancia aplica el retracto que da la ley.",
        ),
    ]
    if politica.garantia_de_autenticidad:
        lista.append(
            Punto(
                "Autenticidad",
                "Todas son originales. Si el fabricante o un distribuidor autorizado "
                "confirma por escrito que no, te devuelvo todo lo que pagaste.",
            )
        )
    if politica.encargos:
        lista.append(
            Punto(
                "Encargos",
                f"Te consigo la tuya con un anticipo del {politica.anticipo_encargos_pct} % "
                "y el saldo al recibirla.",
            )
        )
    return lista


def texto(whatsapp: str | None, politica: PoliticaDeCompra = DE_FABRICA) -> str:
    """El texto completo (para la descripción de la historia destacada o para pegar)."""
    lineas = ["Cómo comprar", ""]
    for punto in puntos(politica):
        lineas.append(f"{punto.titulo}: {punto.detalle}")
    numero = whatsapp_limpio(whatsapp)
    lineas.append("")
    lineas.append(f"Escríbeme al {numero}." if numero else "Escríbeme por mensaje.")
    return "\n".join(lineas)
