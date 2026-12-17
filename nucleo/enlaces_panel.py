"""Los links al panel que van en los avisos. Solo abren en este computador, con el panel abierto."""

from urllib.parse import quote

PUERTO = 8512  # el mismo de .streamlit/config.toml (una prueba lo revisa)
PARAMETRO = "chaqueta"


def de_pantalla(ruta: str) -> str:
    return f"http://127.0.0.1:{PUERTO}/{ruta}"


def de_chaqueta(chaqueta_id: str) -> str:
    """Abre Candidatas mostrando solo esa chaqueta («ebay:…» o «cand:…»)."""
    return f"{de_pantalla('candidatas')}?{PARAMETRO}={quote(chaqueta_id, safe='')}"
