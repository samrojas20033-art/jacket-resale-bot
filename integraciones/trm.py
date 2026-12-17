"""TRM oficial: conjunto abierto `32sa-8pi3` de datos.gov.co (Superfinanciera).

Devuelve la TRM vigente del día y, en fines de semana y festivos, la última vigente (la fila
más reciente cuya vigencia ya empezó). Valida la forma de la respuesta: si el sitio cambia
su formato o trae un valor absurdo, falla con un error claro y el servicio usa el valor manual.
"""

import json
import re
import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from integraciones.red import (
    Dormir,
    ErrorDeRedError,
    Resolver,
    RespuestaCruda,
    Transporte,
    obtener,
    resolver_real,
    transporte_real,
)
from nucleo.dinero import TRM, ValorInvalidoError

URL_BASE = "https://www.datos.gov.co/resource/32sa-8pi3.json"
TRM_MINIMA = Decimal(100)
TRM_MAXIMA = Decimal(100_000)
_NUMERO = re.compile(r"\d{1,6}(?:\.\d{1,6})?")


class RespuestaTRMInvalidaError(ErrorDeRedError):
    """datos.gov.co respondió algo que no entiendo (cambió el formato o trae un valor absurdo)."""


@dataclass(frozen=True, slots=True)
class TRMOficial:
    valor: TRM
    vigente_desde: date


def _url(hoy: date) -> str:
    consulta = {
        "$where": f"vigenciadesde <= '{hoy.isoformat()}T23:59:59.999'",
        "$order": "vigenciadesde DESC",
        "$limit": "1",
    }
    return f"{URL_BASE}?{urlencode(consulta)}"


def _fecha(texto: object) -> date:
    if not isinstance(texto, str):
        raise RespuestaTRMInvalidaError("La fecha de la TRM no viene como texto")
    try:
        return date.fromisoformat(texto[:10])
    except ValueError as error:
        raise RespuestaTRMInvalidaError("La fecha de la TRM no se entiende") from error


def leer_respuesta(cuerpo: bytes, hoy: date) -> TRMOficial:
    """Valida y lee la respuesta JSON del conjunto de datos."""
    try:
        datos = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RespuestaTRMInvalidaError("datos.gov.co no devolvió datos legibles") from error
    if not isinstance(datos, list) or not datos or not isinstance(datos[0], dict):
        raise RespuestaTRMInvalidaError("datos.gov.co no trajo ninguna TRM")
    fila: dict[str, object] = datos[0]  # pyright: ignore[reportUnknownVariableType]
    texto = fila.get("valor")
    if not isinstance(texto, str) or not _NUMERO.fullmatch(texto.strip()):
        raise RespuestaTRMInvalidaError("El valor de la TRM no se entiende")
    if fila.get("unidad") != "COP":
        raise RespuestaTRMInvalidaError("La TRM no viene en pesos (COP)")
    try:
        valor = Decimal(texto.strip())
    except InvalidOperation as error:  # pragma: no cover - ya validado por la expresión
        raise RespuestaTRMInvalidaError("El valor de la TRM no se entiende") from error
    if not TRM_MINIMA <= valor <= TRM_MAXIMA:
        raise RespuestaTRMInvalidaError("El valor de la TRM no es creíble")
    desde = _fecha(fila.get("vigenciadesde"))
    if desde > hoy:
        raise RespuestaTRMInvalidaError("La TRM trae una vigencia futura")
    try:
        return TRMOficial(TRM(valor), desde)
    except ValorInvalidoError as error:  # pragma: no cover - el rango ya la descarta
        raise RespuestaTRMInvalidaError("El valor de la TRM no es válido") from error


def consultar_trm(
    hoy: date,
    *,
    transporte: Transporte = transporte_real,
    resolver: Resolver = resolver_real,
    dormir: Dormir = time.sleep,
) -> TRMOficial:
    """Pide a datos.gov.co la TRM vigente en `hoy` (fecha de Bogotá), con 2 reintentos."""
    respuesta = obtener(
        _url(hoy),
        transporte=transporte,
        resolver=resolver,
        timeout_s=10.0,
        max_bytes=64 * 1024,
        reintentos=2,
        dormir=dormir,
    )
    if respuesta.estado != 200:
        raise ErrorDeRedError(f"datos.gov.co respondió con el código {respuesta.estado}")
    return leer_respuesta(respuesta.cuerpo, hoy)


# --- Versión simulada (pruebas y modo demostración) -------------------------------------


def transporte_simulado(valor: str = "3500.00", desde: str = "2026-01-01") -> Transporte:
    """Un transporte que responde como datos.gov.co, sin internet."""
    cuerpo = json.dumps(
        [
            {
                "valor": valor,
                "unidad": "COP",
                "vigenciadesde": f"{desde}T00:00:00.000",
                "vigenciahasta": f"{desde}T00:00:00.000",
            }
        ]
    ).encode()

    def transporte(url: str, timeout_s: float, max_bytes: int) -> RespuestaCruda:
        del url, timeout_s, max_bytes
        return RespuestaCruda(200, {"Content-Type": "application/json"}, cuerpo)

    return transporte
