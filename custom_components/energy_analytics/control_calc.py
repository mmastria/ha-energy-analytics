"""Controle da bateria (Planner): piso de descarga hora a hora, igual ao do simulador.

Porte exato de `floorAt`/`Sd` de `www/planner_sim.js` para tempo real. Parte pura: sem homeassistant,
roda nos testes sob `uv run`. A previsao entra como (p10, p50) em kWh do dia; o perfil de consumo e o
nascer do sol vem do historico (`perfil_de_horas`).
"""
from __future__ import annotations

import datetime as dt
import math

SOL_MIN_KWH = 0.2   # hora "com sol": media de geracao >= 0,2 kWh (igual ao sim: findIndex(x>=0.2))


def _regras(v: dict) -> dict:
    """Valores das 16 entidades -> constantes do simulador (porcentagens viram fracao)."""
    ec = math.sqrt(v["eficiencia_bateria"] / 100)
    ei = v["eficiencia_inversor"] / 100
    cap = v["capacidade"]
    return {
        "socMax": v["soc_meta"], "socMin": v["soc_minimo"], "cap": cap, "pmax": v["potencia_maxima"],
        "dStart": int(v["inicio_descarga"]), "wP10": v["p10_noite"] / 100,
        "folga": 1 + v["folga_noite"] / 100, "ei": ei,
        "pctIn": ec * 100 / cap, "acPct": cap / 100 * ec * ei,
    }


def perfil_de_horas(d0: str, h: list, ei: float) -> dict:
    """Perfil por mes a partir de `planner_data.h` (linhas [rede, injetado, solar, carga, descarga, ...]).

    Devolve {"L": {mes: [24 kWh medios de consumo]}, "sr": {mes: hora do nascer do sol}}.
    """
    ini = dt.date.fromisoformat(d0)
    n = len(h) // 24
    L, S, cnt = {}, {}, {}
    for i in range(n):
        m = (ini + dt.timedelta(days=i)).month
        if m not in L:
            L[m], S[m], cnt[m] = [0.0] * 24, [0.0] * 24, 0
        cnt[m] += 1
        for k in range(24):
            g, x, s, c, b = h[i * 24 + k][:5]
            L[m][k] += max(0.0, g - x + ei * (s + b - c))
            S[m][k] += s
    sr = {}
    for m in L:
        L[m] = [v / cnt[m] for v in L[m]]
        S[m] = [v / cnt[m] for v in S[m]]
        sr[m] = next((k for k, v in enumerate(S[m]) if v >= SOL_MIN_KWH), 0) if sum(S[m]) > 0 else 0
    return {"L": L, "sr": sr}


def sd(regras: dict, previsao) -> float:
    """SOC (%) com que a noite deve terminar no nascer do sol, dada a previsao (p10, p50) do dia.

    Sem previsao: SOC meta (nao descarrega: conservador)."""
    r = _regras(regras) if "pctIn" not in regras else regras
    if previsao is None:
        return r["socMax"]
    p10, p50 = previsao
    fd = r["wP10"] * p10 + (1 - r["wP10"]) * p50
    r0 = min(fd, r["pmax"] * 24) / r["folga"]
    return max(r["socMin"], r["socMax"] - r0 * r["pctIn"])


def piso(agora: dt.datetime, regras: dict, perfil: dict, prev_hoje, prev_amanha) -> dict:
    """Piso de SOC (%) para a hora `agora.hour` e a fase ("dia" | "noite" | "sem_dados").

    Equivale a `fl` do simulador na hora h: floorAt(h+1) se h esta na madrugada (h < nascer do sol)
    ou na noite (h >= inicio da descarga); SOC meta no resto do dia.
    """
    r = _regras(regras)
    h, m = agora.hour, agora.month
    mN = (agora + dt.timedelta(days=1)).month
    if m not in perfil["L"] or mN not in perfil["L"]:
        return {"piso": r["socMax"], "fase": "sem_dados", "sd_hoje": None, "sd_amanha": None}
    s0, sN = perfil["sr"][m], perfil["sr"][mN]
    sd_hoje, sd_amanha = sd(r, prev_hoje), sd(r, prev_amanha)
    morn, eve = h < s0, h >= r["dStart"]
    if not (morn or eve):
        return {"piso": r["socMax"], "fase": "dia", "sd_hoje": sd_hoje, "sd_amanha": sd_amanha}
    t, ac, L = h + 1, r["acPct"], perfil["L"]
    if t <= s0:
        x = sd_hoje + sum(L[m][k] for k in range(t, s0)) / ac
    else:
        cauda = sum(L[mN][k] for k in range(sN))
        x = sd_amanha + cauda / ac + sum(L[m][k] for k in range(t, 24)) / ac
    return {"piso": min(r["socMax"], x), "fase": "noite", "sd_hoje": sd_hoje, "sd_amanha": sd_amanha}


def piso_arredondado(p: float) -> float:
    """Para cima, no passo de 0,1 % do `number.inverter_backup_power_soc` (nunca descarrega a mais)."""
    return math.ceil(p * 10 - 1e-9) / 10
