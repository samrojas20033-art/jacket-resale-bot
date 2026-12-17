"""Formato único de pesos, dólares, porcentajes y fechas para todo el panel.

Es el único lugar que da formato a estos valores. Con `oculto=True` ("Ocultar montos") se
devuelve `OCULTO`, sin ninguna cifra.
"""

from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from nucleo.dinero import TRM, CentavosUSD, Pesos
from nucleo.fechas import a_bogota

OCULTO = "••••"

_CIEN = Decimal(100)
_DOS_DECIMALES = Decimal("0.01")
_UN_DECIMAL = Decimal("0.1")


def _miles(entero: int) -> str:
    return f"{entero:,}".replace(",", ".")


def formato_pesos(monto: Pesos, *, oculto: bool = False) -> str:
    """$1.200.000 (negativos: -$349.213)."""
    if oculto:
        return OCULTO
    signo = "-" if monto.valor < 0 else ""
    return f"{signo}${_miles(abs(monto.valor))}"


def formato_dolares(monto: CentavosUSD, *, oculto: bool = False) -> str:
    """USD 1.000,00 (negativos: -USD 1,50)."""
    if oculto:
        return OCULTO
    signo = "-" if monto.valor < 0 else ""
    dolares, centavos = divmod(abs(monto.valor), 100)
    return f"{signo}USD {_miles(dolares)},{centavos:02d}"


def formato_trm(trm: TRM) -> str:
    """Pesos por dólar con dos decimales: $3.517,43. Es un dato público: no se oculta."""
    centavos = int((trm.valor * _CIEN).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    pesos, resto = divmod(centavos, 100)
    return f"${_miles(pesos)},{resto:02d}"


def formato_porcentaje(fraccion: Decimal, *, oculto: bool = False) -> str:
    """Una fracción como porcentaje: 0.125 → 12,5%; 0.6 → 60%. Hasta dos decimales."""
    if oculto:
        return OCULTO
    porcentaje = (fraccion * _CIEN).quantize(_DOS_DECIMALES, rounding=ROUND_HALF_UP)
    texto = f"{porcentaje:f}".rstrip("0").rstrip(".")
    if texto in ("-0", ""):
        texto = "0"
    return f"{texto.replace('.', ',')}%"


def formato_entero(numero: int) -> str:
    """Un conteo con punto de miles: 4.800. No es dinero: no se oculta."""
    return _miles(numero)


def formato_un_decimal(numero: Decimal) -> str:
    """Un número que no es dinero, con hasta un decimal: 23.30 → 23,3; 20 → 20."""
    redondo = numero.quantize(_UN_DECIMAL, rounding=ROUND_HALF_UP)
    return f"{redondo:f}".removesuffix(".0").replace(".", ",")


def formato_puntos(puntos: Decimal) -> str:
    """Puntos del puntaje con hasta un decimal y su signo: 28 → +28; -7.25 → -7,3."""
    redondo = puntos.quantize(_UN_DECIMAL, rounding=ROUND_HALF_UP)
    texto = f"{abs(redondo):f}".removesuffix(".0").replace(".", ",")
    return f"{'-' if redondo < 0 else '+'}{texto}"


def formato_fecha(valor: datetime | date) -> str:
    """30/11/2026. Un `datetime` se muestra en el día de Bogotá."""
    dia = a_bogota(valor).date() if isinstance(valor, datetime) else valor
    return dia.strftime("%d/%m/%Y")


_NOMBRES_DE_MES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def formato_mes(dia: date) -> str:
    """«noviembre de 2026»."""
    return f"{_NOMBRES_DE_MES[dia.month - 1]} de {dia.year}"


def formato_fecha_hora(momento: datetime) -> str:
    """30/11/2026 21:30, en hora de Bogotá."""
    return a_bogota(momento).strftime("%d/%m/%Y %H:%M")


def formato_restante(queda: timedelta) -> str:
    """Cuenta regresiva: «2 días 3 h», «5 h 20 min» o «12 min»."""
    minutos = max(int(queda.total_seconds() // 60), 0)
    horas, minutos = divmod(minutos, 60)
    dias, horas = divmod(horas, 24)
    if dias:
        return f"{dias} {'día' if dias == 1 else 'días'} {horas} h"
    if horas:
        return f"{horas} h {minutos} min"
    return f"{minutos} min"
