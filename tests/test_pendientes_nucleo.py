"""El orden de los pendientes de «Hoy»."""

from datetime import date, timedelta

from hypothesis import given
from hypothesis import strategies as st

from nucleo.pendientes import Pendiente, Tipo, Urgencia, ordenar, urgencia_de_plazo

_HOY = date(2026, 11, 20)
_FECHAS = st.dates(min_value=date(2026, 1, 1), max_value=date(2027, 12, 31))
_PENDIENTES = st.builds(
    Pendiente,
    tipo=st.sampled_from(Tipo),
    urgencia=st.sampled_from(Urgencia),
    titulo=st.just("t"),
    detalle=st.just("d"),
    objetivo=st.text(alphabet="abc", max_size=3),
    fecha=st.none() | _FECHAS,
)


def test_urgencia_segun_lo_que_falta_para_el_plazo() -> None:
    esperado = {
        -3: Urgencia.YA,
        0: Urgencia.YA,
        1: Urgencia.PRONTO,
        2: Urgencia.PRONTO,
        3: Urgencia.NORMAL,
    }
    for dias, urgencia in esperado.items():
        assert urgencia_de_plazo(_HOY + timedelta(days=dias), _HOY) is urgencia


def test_primero_lo_urgente_y_sin_fecha_al_final() -> None:
    def uno(urgencia: Urgencia, fecha: date | None, objetivo: str) -> Pendiente:
        return Pendiente(Tipo.SALDO, urgencia, "t", "d", objetivo, fecha)

    desordenados = [
        uno(Urgencia.NORMAL, _HOY, "c"),
        uno(Urgencia.YA, None, "b"),
        uno(Urgencia.YA, _HOY, "a"),
        uno(Urgencia.YA, _HOY - timedelta(days=1), "z"),
    ]
    assert [p.objetivo for p in ordenar(desordenados)] == ["z", "a", "b", "c"]


@given(st.lists(_PENDIENTES, max_size=20))
def test_ordenar_no_pierde_nada_y_respeta_la_urgencia(pendientes: list[Pendiente]) -> None:
    ordenados = ordenar(pendientes)
    assert len(ordenados) == len(pendientes)
    assert all(p in ordenados for p in pendientes)
    urgencias = [p.urgencia for p in ordenados]
    assert urgencias == sorted(urgencias)
    assert ordenar(reversed(ordenados)) == ordenar(ordenados)
