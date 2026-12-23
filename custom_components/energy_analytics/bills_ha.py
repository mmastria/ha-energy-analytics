"""Rede medida pelo HA nos mesmos periodos das contas da EDP (aba Contas EDP).

A conta so' traz a DATA das leituras. O dia da leitura e' dividido numa HORA cheia: o que vem antes
fica na conta que termina nele, o resto na que comeca. A hora de cada data e' a que, no conjunto das
contas encadeadas, deixa menor a soma dos quadrados das diferencas EDP - HA (consumo e injecao,
com a mesma hora para os dois). Ou seja: a hora e' AJUSTADA aos dados, nao lida do medidor.

Funcoes puras no topo; imports do HA dentro de `fetch`. SOMENTE SELECT.
"""
from __future__ import annotations

import bisect
import datetime as dt

HORAS = range(25)  # 0 = o dia inteiro fica com a conta que comeca; 24 = com a que termina


class Serie:
    """Acumulado de um sensor a partir das linhas horarias (ts, delta)."""

    def __init__(self, linhas):
        linhas = sorted(linhas)
        self.ts = [t for t, _ in linhas]
        self.acc = [0.0]
        for _, d in linhas:
            self.acc.append(self.acc[-1] + max(0.0, float(d)))

    def cobre(self, lo: float, hi: float) -> bool:
        """Ha' algum dado entre o dia da primeira leitura e o da segunda (mesmo que so' parte)."""
        return bool(self.ts) and self.ts[0] < hi + 86400 and self.ts[-1] >= lo

    def dias_sem_inicio(self, lo: float) -> int:
        """Dias do periodo anteriores ao primeiro dado do sensor."""
        return max(0, int((self.ts[0] - lo) // 86400)) if self.ts else 0

    def dias_zerados(self, lo: float, hi: float) -> int:
        """Dias inteiros entre as leituras sem 0,5 kWh: casa habitada nao fica assim, e' falha."""
        n, t = 0, lo + 86400
        while t < hi:
            n += self.antes(t + 86400) - self.antes(t) < 0.5
            t += 86400
        return n

    def antes(self, t: float) -> float:
        return self.acc[bisect.bisect_left(self.ts, t)]


def comparar(contas: list, consumo: Serie, injecao: Serie, epoca) -> dict:
    """{referencia: {consumo, injecao, hora_inicio, hora_fim, falhas}}; None onde o HA nao tem dado
    nenhum no periodo; `falhas` = dias do periodo sem medicao (o valor entra assim mesmo).

    `epoca(data)` -> epoch da meia-noite local."""
    D = dt.date.fromisoformat
    periodos = []
    for c in contas:
        try:
            a, z = D(c["periodo"]["inicio"]), D(c["periodo"]["fim"])
        except (KeyError, TypeError, ValueError):
            continue
        lo, hi = epoca(a), epoca(z)
        series = [(consumo, c.get("consumo_kwh"), "consumo"), (injecao, c.get("injetado_mes_kwh"), "injecao")]
        series = [(s, edp, nome) for s, edp, nome in series if z > a and s.cobre(lo, hi)]
        if series:
            falhas = max([consumo.dias_zerados(lo, hi)] + [s.dias_sem_inicio(lo) for s, _, _ in series])
            periodos.append({"ref": c["referencia"], "a": a, "z": z, "lo": lo, "hi": hi, "series": series,
                             "falhas": falhas})
    periodos.sort(key=lambda p: p["a"])

    def kwh(p, s, h0, h1):
        return s.antes(p["hi"] + h1 * 3600) - s.antes(p["lo"] + h0 * 3600)

    def custo(p, h0, h1):
        if p["falhas"]:          # periodo incompleto nao ajusta a hora: distorceria os vizinhos
            return 0.0
        return sum((float(edp) - kwh(p, s, h0, h1)) ** 2 for s, edp, _ in p["series"] if edp is not None)

    saida = {}
    i = 0
    while i < len(periodos):
        j = i + 1
        while j < len(periodos) and periodos[j]["a"] == periodos[j - 1]["z"]:
            j += 1
        cadeia = periodos[i:j]
        # programacao dinamica: melhor[h] = menor custo ate' aqui com a leitura final as `h` horas
        melhor, voltas = {h: 0.0 for h in HORAS}, []
        for p in cadeia:
            passo, volta = {}, {}
            for h1 in HORAS:
                # empate (conta sem valor da EDP, noite sem fluxo): a hora mais perto do meio-dia
                h0 = min(HORAS, key=lambda h: (round(melhor[h] + custo(p, h, h1), 6), abs(h - 12)))
                passo[h1], volta[h1] = melhor[h0] + custo(p, h0, h1), h0
            melhor = passo
            voltas.append(volta)
        h1 = min(HORAS, key=lambda h: (round(melhor[h], 6), abs(h - 12)))
        for p, volta in zip(reversed(cadeia), reversed(voltas)):
            h0 = volta[h1]
            r = {"consumo": None, "injecao": None, "hora_inicio": h0, "hora_fim": h1,
                 "falhas": p["falhas"]}
            for s, _, nome in p["series"]:
                r[nome] = round(kwh(p, s, h0, h1), 1)
            saida[p["ref"]] = r
            h1 = h0
        i = j
    return saida


async def fetch(hass, contas: list) -> dict:
    """Le as linhas horarias da rede (fontes do painel de Energia) e compara com as contas."""
    from zoneinfo import ZoneInfo

    from .energy_tree import async_get_tree
    from .planner_data import _SQL_HORAS
    from .recorder_db import query

    inicios = [c["periodo"]["inicio"] for c in contas if (c.get("periodo") or {}).get("inicio")]
    if not inicios:
        return {}
    tree = await async_get_tree(hass)
    tz = ZoneInfo(hass.config.time_zone)

    def epoca(d: dt.date) -> float:
        return dt.datetime.combine(d, dt.time(0, 0), tz).timestamp()

    # o recorder desta casa comeca em 2024: nao adianta pedir antes disso
    lo = max(epoca(dt.date.fromisoformat(min(inicios))), epoca(dt.date(2023, 12, 1)))
    linhas = await query(hass, _SQL_HORAS, {
        "ids": [tree.GRID_IN, tree.GRID_OUT], "lo": lo, "back": lo - 30 * 86400,
        "hi": dt.datetime.now(tz).timestamp()}, expanding=("ids",))

    def _calcular():
        por = {tree.GRID_IN: [], tree.GRID_OUT: []}
        for sid, ts, d in linhas:
            por[sid].append((float(ts), d))
        return comparar(contas, Serie(por[tree.GRID_IN]), Serie(por[tree.GRID_OUT]), epoca)

    return await hass.async_add_executor_job(_calcular)
