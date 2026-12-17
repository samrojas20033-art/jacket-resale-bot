"""El número clásico de un anuncio, sacado de un link de eBay pegado o llegado en una alerta."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True, slots=True)
class LinkEbay:
    numero: str
    variacion: str | None  # la talla o el color elegidos, si el link los dice


def leer_link(url: str) -> LinkEbay | None:
    """Nada si no es un link de anuncio de ebay.com (los links cortos no traen el número)."""
    try:
        partes = urlsplit(url.strip())
        host = (partes.hostname or "").lower()
    except ValueError:
        return None
    if partes.scheme not in ("http", "https"):
        return None
    if host != "ebay.com" and not host.endswith(".ebay.com"):
        return None
    hallado = re.fullmatch(r"/itm/(?:[^/]+/)?([0-9]{9,15})/?", partes.path)
    if hallado is None:
        return None
    variacion = parse_qs(partes.query).get("var", [""])[0]
    valida = re.fullmatch(r"[1-9][0-9]{0,19}", variacion) is not None
    return LinkEbay(hallado.group(1), variacion if valida else None)


def numero_visible(id_externo: str) -> str:
    """El número del anuncio como se ve en eBay: de «v1|123|0», que da su API, sale «123»."""
    partes = id_externo.split("|")
    return partes[1] if len(partes) == 3 and partes[0] == "v1" else id_externo
