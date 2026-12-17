"""Avisos por Telegram (Bot API oficial). El bot solo envía.

- Un único método: `sendMessage`. Nunca se leen ni se contestan mensajes.
- Texto plano (sin `parse_mode`), para que un texto de afuera no arme formato ni links ocultos,
  y sin vista previa de los links.
- El token va dentro de la dirección: los errores los escribe el bot y no encadenan el error
  original, que podría repetirla.
- Se reintentan las fallas de conexión y del sitio (5xx). Un "no" (token o chat malos, o
  demasiados mensajes) no se insiste. Si la conexión se corta justo después de que Telegram
  recibió el mensaje, el reintento puede repetirlo: es preferible a perder un aviso.
"""

import json
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import cast

from integraciones.red import (
    Dormir,
    ErrorDeRedError,
    LinkNoPermitidoError,
    RespuestaCruda,
    TransporteApi,
    transporte_api_real,
)
from nucleo.mensajes import dividir

URL_BASE = "https://api.telegram.org"
TIEMPO_LIMITE_S = 10.0
TAMANO_MAXIMO = 256 * 1024  # la respuesta repite el mensaje enviado
REINTENTOS = 2
ESPERA_INICIAL_S = 1.0
_TOKEN = re.compile(r"\d{5,}:[A-Za-z0-9_-]{10,}")
_CHAT = re.compile(r"-?\d{1,20}")


class TelegramError(ErrorDeRedError):
    """No se pudo enviar el aviso. `partes_enviadas` dice desde cuál seguir."""

    partes_enviadas: int = 0


class TelegramRechazaError(TelegramError):
    """Telegram no acepta el token o el chat: reintentar no sirve hasta corregirlo."""


class TelegramLimiteError(TelegramError):
    """Demasiados mensajes seguidos: hay que esperar `esperar_s` segundos."""

    def __init__(self, mensaje: str, esperar_s: int | None) -> None:
        super().__init__(mensaje)
        self.esperar_s = esperar_s


@dataclass(frozen=True, slots=True)
class CredencialesTelegram:
    token: str = field(repr=False)
    chat_id: str = field(repr=False)

    def __post_init__(self) -> None:
        # El token va en la dirección: solo se acepta con la forma que entrega BotFather.
        if not _TOKEN.fullmatch(self.token):
            raise TelegramRechazaError("El token de Telegram no tiene la forma que da BotFather")
        if not _CHAT.fullmatch(self.chat_id):
            raise TelegramRechazaError("El número del chat de Telegram debe ser solo un número")


def _leer(cuerpo: bytes) -> dict[str, object]:
    try:
        datos: object = json.loads(cuerpo.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError:
        return {}
    return cast("dict[str, object]", datos) if isinstance(datos, dict) else {}


def _espera_pedida(datos: Mapping[str, object]) -> int | None:
    parametros = datos.get("parameters")
    if not isinstance(parametros, dict):
        return None
    segundos = cast("dict[str, object]", parametros).get("retry_after")
    return segundos if isinstance(segundos, int) and segundos > 0 else None


def _revisar(respuesta: RespuestaCruda) -> None:
    """No hace nada si Telegram confirmó el envío; si no, el error en español."""
    datos = _leer(respuesta.cuerpo)
    estado = respuesta.estado
    if estado == 200 and datos.get("ok") is True:
        return
    if estado in (401, 404):
        raise TelegramRechazaError("Telegram no reconoce el token del bot: revísalo")
    if estado in (400, 403):
        raise TelegramRechazaError(
            "Telegram no deja escribir en ese chat: revisa el número y que le hayas dado "
            "«Iniciar» a tu bot"
        )
    if estado == 429:
        raise TelegramLimiteError(
            "Telegram pide esperar antes de enviar más avisos", _espera_pedida(datos)
        )
    if estado == 200:
        raise TelegramError("Telegram respondió algo que no entiendo")
    raise TelegramError(f"Telegram respondió con el código {estado}")


class ClienteTelegram:
    """Envía avisos a un solo chat."""

    def __init__(
        self,
        credenciales: CredencialesTelegram,
        *,
        transporte: TransporteApi = transporte_api_real,
        dormir: Dormir = time.sleep,
    ) -> None:
        self._credenciales = credenciales
        self._transporte = transporte
        self._dormir = dormir

    def enviar(self, texto: str, *, desde: int = 0) -> int:
        """Envía `texto`, partido si es largo, y devuelve en cuántas partes quedó.

        `desde` salta las partes que ya salieron en un intento anterior.
        """
        partes = dividir(texto)
        if not partes:
            raise ValueError("no hay nada que enviar")
        for numero in range(desde, len(partes)):
            try:
                self._enviar_parte(partes[numero])
            except TelegramError as error:
                error.partes_enviadas = numero
                raise
        return len(partes)

    def _enviar_parte(self, parte: str) -> None:
        cuerpo = json.dumps(
            {
                "chat_id": self._credenciales.chat_id,
                "text": parte,
                "link_preview_options": {"is_disabled": True},
            }
        ).encode("utf-8")
        espera = ESPERA_INICIAL_S
        for intento in range(REINTENTOS + 1):
            ultimo = intento == REINTENTOS
            try:
                respuesta = self._pedir(cuerpo)
            except ErrorDeRedError:
                if ultimo:
                    # `from None`: el error original puede traer la dirección con el token.
                    raise TelegramError("No pude conectarme con Telegram") from None
            else:
                if respuesta.estado < 500 or ultimo:
                    _revisar(respuesta)
                    return
            self._dormir(espera)
            espera *= 2

    def _pedir(self, cuerpo: bytes) -> RespuestaCruda:
        url = f"{URL_BASE}/bot{self._credenciales.token}/sendMessage"
        try:
            return self._transporte(
                "POST",
                url,
                {"Content-Type": "application/json"},
                cuerpo,
                TIEMPO_LIMITE_S,
                TAMANO_MAXIMO,
            )
        except LinkNoPermitidoError:
            raise TelegramError(
                "La conexión con Telegram apunta a este computador o a la red local (VPN o DNS)"
            ) from None


# --- Versión simulada (pruebas y modo demostración) -------------------------------------


class TelegramSimulado:
    """Un transporte que responde como Telegram y guarda lo que "envió", sin internet.

    `estados` son los códigos de las primeras respuestas; después todo sale bien.
    """

    def __init__(self, *estados: int) -> None:
        self._estados = list(estados)
        self.enviados: list[dict[str, object]] = []
        self.direcciones: list[str] = []

    @property
    def textos(self) -> list[str]:
        return [str(m["text"]) for m in self.enviados]

    def __call__(
        self,
        metodo: str,
        url: str,
        encabezados: Mapping[str, str],
        cuerpo: bytes | None,
        timeout_s: float,
        max_bytes: int,
    ) -> RespuestaCruda:
        del metodo, encabezados, timeout_s, max_bytes
        self.direcciones.append(url)
        estado = self._estados.pop(0) if self._estados else 200
        if estado == 200:
            self.enviados.append(_leer(cuerpo or b""))
        respuesta = {"ok": estado == 200, "result": {}, "parameters": {"retry_after": 30}}
        return RespuestaCruda(estado, {}, json.dumps(respuesta).encode())
