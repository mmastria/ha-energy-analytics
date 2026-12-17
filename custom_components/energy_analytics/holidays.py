"""Dia util: seg-sex menos feriados nacionais, do estado e da cidade de Sao Paulo (instancia unica).

Mesma lista do prototipo (`prep.py`): Carnaval so' a terca, como la.
Funcao pura — sem homeassistant, sem I/O.
"""
from __future__ import annotations

import datetime as dt

# (mes, dia) fixos: nacionais + 25/01 (cidade de SP) + 09/07 (estado de SP).
_FIXOS = frozenset({
    (1, 1), (1, 25), (4, 21), (5, 1), (7, 9), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25),
})


def pascoa(ano: int) -> dt.date:
    """Domingo de Pascoa (algoritmo gregoriano anonimo)."""
    a = ano % 19
    b, c = divmod(ano, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes, dia = divmod(h + l - 7 * m + 114, 31)
    return dt.date(ano, mes, dia + 1)


def feriados_moveis(ano: int) -> frozenset[dt.date]:
    p = pascoa(ano)
    d = dt.timedelta
    # Carnaval (terca), Sexta-feira Santa, Corpus Christi
    return frozenset({p - d(days=47), p - d(days=2), p + d(days=60)})


def eh_feriado(dia: dt.date) -> bool:
    return (dia.month, dia.day) in _FIXOS or dia in feriados_moveis(dia.year)


def dia_util(dia: dt.date) -> bool:
    return dia.weekday() < 5 and not eh_feriado(dia)
