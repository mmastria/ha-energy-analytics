"""Dados do Planner: horas, previsao Solcast, dias uteis e custo por dia.

Payload de `fetch` (consumido pelo planner.js):
    d0, n, h:[[g,x,s,c,b,bk]*24*n], fc:[[p10,p50,origem]], util:[0|1],
    cost:[[fg,fx,c,i,bc,bi]]|None, fixed:float|None, bills_used:[ref],
    borrowed_days:int, gaps:[iso], aviso_contas:str|None

Colunas de `h` (a ordem do prototipo `sim.js`: casa = g - x + s + descarga - carga):
g=rede importada, x=exportada, s=solar, c=CARGA da bateria (batteries_total_charge),
b=DESCARGA da bateria (batteries_total_discharge), bk=backup (soma dos 2 circuitos).

Previsao `origem`: "attrs" (P10 e P50 reais dos atributos), "estado" (so' o state do statistics;
a outra ponta e' estimada pela razao P50/P10), "mediana" (dia sem nenhuma previsao gravada:
P10 = mediana do mes, P50 estimado).

SOMENTE SELECT, via `recorder_db.query` (executor do recorder). Parse de arquivo e contas no
executor geral. Funcoes puras no topo; imports do HA ficam DENTRO de `fetch`, para os testes
rodarem sem Home Assistant.
"""
from __future__ import annotations

import bisect

import datetime as dt
import json
import os
import statistics as stats
from collections import defaultdict
from zoneinfo import ZoneInfo

try:  # dentro do HA (pacote) ou carregado solto pelos testes
    from . import const
    from .holidays import dia_util
except ImportError:  # pragma: no cover
    import const
    from holidays import dia_util

COLS = ("g", "x", "s", "c", "b", "bk")
_SOLCAST_P50_DESDE = dt.date.fromisoformat(const.SOLCAST_STATE_IS_P50_FROM)
_FAIXAS = (0, .2, .4, .6, .8, 9)
_JANELA_CTX_DIAS = 120   # historico extra p/ estimar a razao P50/P10 e o ceu limpo do mes


# ---------------------------------------------------------------- horas
def horas_de_deltas(rows, d0: dt.date, n: int, ate_idx: int | None = None):
    """rows: (coluna 0..5, hora_idx desde 00:00 de d0, delta). -> (h, gaps).

    Colunas 0..4 = g,x,s,c,b (ultima linha vence); coluna 5 = backup, soma dos circuitos.
    Delta negativo vira 0 (reset de contador, nao fluxo). Hora sem NENHUMA linha nas colunas
    0..4 vira 0 e o dia entra em `gaps`; horas depois de `ate_idx` (futuro) nao contam.
    """
    total = 24 * n
    h = [[0.0] * 6 for _ in range(total)]
    vistas = set()
    for col, idx, d in rows:
        if not (0 <= idx < total) or d is None:
            continue
        v = max(0.0, float(d))
        if col == 5:
            h[idx][5] += v
        elif 0 <= col < 5:
            h[idx][col] = v
            vistas.add(idx)
    limite = total if ate_idx is None else min(total, ate_idx)
    gaps = []
    for k in range(n):
        if any(i not in vistas for i in range(24 * k, min(24 * k + 24, limite))):
            gaps.append((d0 + dt.timedelta(k)).isoformat())
    return h, gaps


# ---------------------------------------------------------------- hoje (real)
def slots_do_dia(rows, soc_rows, lo: float, minutos: int = 5):
    """Um dia real em 48 slots de 30 min. -> (slots, ate_min).

    rows: (coluna 0..4 = g,x,s,c,b, ts, delta) de linhas de `minutos` minutos; soc_rows: (ts, SOC
    medio). Linha de 1 h divide o delta em duas meias horas (mesmo peso meio da Estatistica).
    Cada slot e' [g,x,s,c,b,soc] (soc None se nao houve amostra) ou None sem linha nenhuma.
    `ate_min` = minutos desde 00:00 cobertos pela ultima linha.
    """
    slots = [None] * 48
    soc = defaultdict(list)
    ate = 0

    def slots_de(ts):
        nonlocal ate
        seg = ts - lo
        if not 0 <= seg < 86400:
            return []
        ate = max(ate, int(seg // 60) + minutos)
        ini = int(seg // 1800)
        ks = list(range(ini, min(48, ini + max(1, minutos // 30))))
        for k in ks:
            if slots[k] is None:
                slots[k] = [0.0, 0.0, 0.0, 0.0, 0.0, None]
        return ks

    for col, ts, d in rows:
        if d is None:
            continue
        ks = slots_de(ts)
        for k in ks:
            slots[k][col] += max(0.0, float(d)) / len(ks)
    for ts, v in soc_rows:
        if v is None:
            continue
        for k in slots_de(ts):
            soc[k].append(float(v))
    for k, vals in soc.items():
        slots[k][5] = sum(vals) / len(vals)
    return slots, ate


def cobertura(rows, lo: float, minutos: int = 5) -> int:
    """Quantos pares (sensor, meia hora) do dia tem linha em `rows` = (coluna, ts, delta)."""
    pares = set()
    for col, ts, d in rows:
        seg = ts - lo
        if d is None or not 0 <= seg < 86400:
            continue
        ini = int(seg // 1800)
        pares.update((col, k) for k in range(ini, min(48, ini + max(1, minutos // 30))))
    return len(pares)


def melhor_dia(curto, longo, passado: bool):
    """Escolhe a fonte do dia. curto/longo: (slots, ate_min, cobertura) de 5 min e de 1 h.

    -> (slots, ate_min, fonte). Hoje vale sempre o de 5 min. Dia passado: as horas so' entram se
    cobrirem mais (o de 5 min e' purgado, e nem todo sensor comeca na mesma data), e o dia conta
    como encerrado se tiver algum dado.
    """
    if not passado:
        return curto[0], curto[1], "5min"
    esc, fonte = (longo, "1h") if longo[2] > curto[2] else (curto, "5min")
    return esc[0], 1440 if esc[2] else 0, fonte


# ---------------------------------------------------------------- previsao
def _ceu_limpo(solar_por_dia: dict) -> dict:
    """mes -> 3o maior dia de geracao do mes (menos se houver menos de 3 dias)."""
    por_mes = defaultdict(list)
    for d, v in solar_por_dia.items():
        por_mes[d.month].append(v)
    return {m: (sorted(v)[-3] if len(v) >= 3 else max(v)) for m, v in por_mes.items() if v}


def _faixa(q: float) -> int:
    for i in range(len(_FAIXAS) - 1):
        if _FAIXAS[i] <= q < _FAIXAS[i + 1]:
            return i
    return len(_FAIXAS) - 2


def previsoes(stat_rows, attr_rows, solar_por_dia: dict, dias: list) -> list:
    """Previsao de cada dia de `dias` = a da noite anterior. -> [[p10, p50, origem]].

    stat_rows: (dia_previsto, state do statistics); attr_rows: (dia_previsto, estimate10,
    estimate) de `states`. `dia_previsto` = dia da noite do snapshot + 1. O state era P10 ate
    2026-11-24 e P50 desde 2026-11-25 (data do snapshot).
    """
    um = dt.timedelta(days=1)
    clear = _ceu_limpo(solar_por_dia)
    ref_clear = max(clear.values()) if clear else None

    def cl(m):
        return clear.get(m, ref_clear)

    attrs = {d: (a, b) for d, a, b in attr_rows if a is not None and b is not None}
    estado = {d: v for d, v in stat_rows if v is not None}

    # razao P50/P10 por faixa de P10 / ceu limpo do mes, sobre os dias que tem os dois
    por_faixa = [[] for _ in range(len(_FAIXAS) - 1)]
    for d, (p10, p50) in attrs.items():
        c = cl(d.month)
        if c and p10 > 0:
            por_faixa[_faixa(p10 / c)].append(p50 / p10)
    razao = [stats.median(v) if v else 1.0 for v in por_faixa]

    def est50(p10, m):
        c = cl(m)
        if not c or p10 <= 0:
            return p10
        return min(p10 * razao[_faixa(p10 / c)], max(c * 1.15, p10))

    def est10(p50, m):
        c = cl(m)
        if not c or p50 <= 0:
            return p50
        # inversa da razao pela faixa de P50 (aproximacao: faixa de p50/ceu limpo)
        r = razao[_faixa(p50 / c)]
        return p50 / r if r > 0 else p50

    p10_conhecidos = defaultdict(list)
    todos_p10 = []
    for d in set(attrs) | set(estado):
        if d in attrs:
            p = attrs[d][0]
        elif d - um < _SOLCAST_P50_DESDE:
            p = estado[d]
        else:
            continue
        p10_conhecidos[d.month].append(p)
        todos_p10.append(p)

    out = []
    for d in dias:
        if d in attrs:
            p10, p50 = attrs[d]
            out.append([round(p10, 2), round(p50, 2), "attrs"])
        elif d in estado:
            v = estado[d]
            if d - um < _SOLCAST_P50_DESDE:
                out.append([round(v, 2), round(est50(v, d.month), 2), "estado"])
            else:
                out.append([round(est10(v, d.month), 2), round(v, 2), "estado"])
        else:
            base = p10_conhecidos.get(d.month) or todos_p10
            p10 = stats.median(base) if base else 0.0
            out.append([round(p10, 2), round(est50(p10, d.month), 2), "mediana"])
    return out


# ---------------------------------------------------------------- contas
def _conta_ok(c) -> bool:
    try:
        if not isinstance(c["referencia"], str):
            return False
        p = c["periodo"]
        D = dt.date.fromisoformat
        if D(p["fim"]) <= D(p["inicio"]):
            return False
        t = c["tarifas"]
        for k in ("te_com_tributos", "tusd_com_tributos"):
            float(t[k])
        return float(c["consumo_kwh"]) > 0 and isinstance(c["valores"], dict) and float(c["total"]) == float(c["total"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def ler_contas(pasta: str):
    """Le `contas.json` (BLOQUEANTE: chamar no executor geral). -> (contas, falhas, erro).

    Nunca levanta. `erro` e' None, "ausente" ou "ilegivel"; contas sem os campos usados
    pelo custo sao descartadas e contadas em `falhas`.
    """
    caminho = os.path.join(pasta, "contas.json")
    try:
        with open(caminho, encoding="utf-8") as f:
            dados = json.load(f)
    except FileNotFoundError:
        return [], [], "ausente"
    except (OSError, ValueError):
        return [], [], "ilegivel"
    if not isinstance(dados, dict) or not isinstance(dados.get("contas"), list):
        return [], [], "ilegivel"
    falhas = [f for f in (dados.get("falhas") or []) if isinstance(f, dict)]
    contas = []
    for c in dados["contas"]:
        if _conta_ok(c):
            contas.append(c)
        else:
            ref = c.get("referencia") if isinstance(c, dict) else None
            falhas.append({"arquivo": ref, "motivo": "conta incompleta"})
    contas.sort(key=lambda c: c["referencia"])
    return contas, falhas, None


def aviso_contas(contas, erro, borrowed: int, n: int, falhas=()) -> str | None:
    """Texto para o Planner quando R$ falta ou e' parcial; None se esta tudo certo."""
    partes = []
    if erro:
        partes.append(f"contas.json {erro} em {const.BILLS_DIR}: mostrando só kWh, sem R$.")
    elif not contas:
        partes.append("Nenhuma conta da EDP lida: mostrando só kWh, sem R$.")
    elif borrowed:
        partes.append(f"{borrowed} de {n} dias usaram preço emprestado de outra conta.")
    if falhas:
        partes.append(f"{len(falhas)} arquivo(s) de conta não puderam ser lidos.")
    return " ".join(partes) or None


def _segmentos(contas):
    """Uma conta -> dias (inicio+1 .. fim), precos e custo fixo por dia."""
    D = dt.date.fromisoformat
    segs = []
    for c in contas:
        try:
            a, z = D(c["periodo"]["inicio"]) + dt.timedelta(1), D(c["periodo"]["fim"])
            t, v = c["tarifas"], c["valores"]
            kwh, inj = float(c["consumo_kwh"]), float(c.get("injetado_kwh") or 0)
            cons = float(t["te_com_tributos"]) + float(t["tusd_com_tributos"])
            cred = float(t.get("credito_te_com_tributos") or 0) + float(t.get("credito_tusd_com_tributos") or 0)
            bc = float(v.get("bandeira") or 0) / kwh
            bi = abs(float(v.get("bandeira_injetada") or 0)) / inj if inj > 0 else 0.0
            energia = sum(float(v.get(k) or 0) for k in ("consumo", "injecao", "bandeira", "bandeira_injetada"))
            fixo = float(c["total"]) - energia
        except (KeyError, TypeError, ValueError):
            continue
        ndias = (z - a).days + 1
        segs.append(dict(ref=c.get("referencia"), a=a, z=z, kwh=kwh, inj=inj, c=cons, i=cred,
                         bc=bc, bi=bi, fixo_dia=fixo / ndias))
    segs.sort(key=lambda s: s["a"])
    return segs


def _seg_do_dia(segs, d):
    """(segmento, emprestado?). Fora de qualquer conta: a ultima anterior, senao a primeira."""
    dentro = [s for s in segs if s["a"] <= d <= s["z"]]
    if dentro:
        return dentro[-1], False
    antes = [s for s in segs if s["z"] < d]
    return (antes[-1] if antes else segs[0]), True


def contas_usadas(contas, dias) -> list:
    segs = _segmentos(contas)
    usadas = []
    for d in dias:
        if segs:
            s, _ = _seg_do_dia(segs, d)
            if s["ref"] not in usadas:
                usadas.append(s["ref"])
    return usadas


def custo_por_dia(contas, ha_g_x_por_dia: dict, dias: list):
    """-> (cost, fixed, borrowed). cost[i] = [fg, fx, c, i, bc, bi] de cada dia de `dias`.

    c/i = R$/kWh consumido e de credito (com tributos); bc/bi = bandeira por kWh; fg/fx =
    kWh da conta / kWh do HA no periodo da conta (so' se o HA cobre o periodo inteiro).
    Dias fora de qualquer conta usam os precos da conta mais proxima com fg = fx = 1 e contam em
    `borrowed`. `fixed` = CIP e demais itens fora de kWh, proporcional aos dias.
    Sem contas validas: (None, None, 0).
    """
    segs = _segmentos(contas or [])
    if not segs:
        return None, None, 0
    for s in segs:
        ds = [s["a"] + dt.timedelta(k) for k in range((s["z"] - s["a"]).days + 1)]
        if all(d in ha_g_x_por_dia for d in ds):
            hg = sum(ha_g_x_por_dia[d][0] for d in ds)
            hx = sum(ha_g_x_por_dia[d][1] for d in ds)
        else:
            hg = hx = 0.0
        s["fg"] = s["kwh"] / hg if hg > 0 else 1.0
        s["fx"] = s["inj"] / hx if hx > 0 and s["inj"] > 0 else 1.0
    cost, fixed, borrowed = [], 0.0, 0
    for d in dias:
        s, emp = _seg_do_dia(segs, d)
        fg, fx = (1.0, 1.0) if emp else (s["fg"], s["fx"])
        borrowed += emp
        cost.append([round(fg, 5), round(fx, 5), round(s["c"], 5), round(s["i"], 5),
                     round(s["bc"], 5), round(s["bi"], 5)])
        fixed += s["fixo_dia"]
    return cost, round(fixed, 2), borrowed


# ---------------------------------------------------------------- SQL (SOMENTE SELECT)
# `back` = ancora do lag: ultima amostra ANTES da janela (invariante 4).
def _cte_deltas(tabela: str) -> str:
    return f"""
    WITH raw AS (
        SELECT m.statistic_id AS sid, st.start_ts AS ts,
               CAST(st.sum AS double precision) AS acc
          FROM {tabela} st
          JOIN {const.TBL_STATISTICS_META} m ON m.id = st.metadata_id
         WHERE m.statistic_id IN :ids
           AND st.start_ts >= :lo AND st.start_ts < :hi
        UNION ALL
        SELECT a.sid, a.ts, a.acc FROM (
            SELECT DISTINCT ON (st.metadata_id)
                   m.statistic_id AS sid, st.start_ts AS ts,
                   CAST(st.sum AS double precision) AS acc
              FROM {tabela} st
              JOIN {const.TBL_STATISTICS_META} m ON m.id = st.metadata_id
             WHERE m.statistic_id IN :ids
               AND st.start_ts < :lo AND st.start_ts >= :back
             ORDER BY st.metadata_id, st.start_ts DESC
        ) a
    ), d AS (
        SELECT sid, ts, acc - lag(acc) OVER (PARTITION BY sid ORDER BY ts) AS d
          FROM raw
    )
"""


_CTE_DELTAS = _cte_deltas(const.TBL_STATISTICS)
_SEL_DELTAS = " SELECT sid, ts, d FROM d WHERE ts >= :lo AND d IS NOT NULL ORDER BY sid, ts"
_SQL_HORAS = _CTE_DELTAS + _SEL_DELTAS
# mesmo calculo sobre as linhas de 5 min (dia de hoje, antes de a hora fechar)
_SQL_CINCO_MIN = _cte_deltas(const.TBL_STATISTICS_SHORT_TERM) + _SEL_DELTAS


def _sql_soc(tabela: str) -> str:
    return f"""
    SELECT st.start_ts, CAST(st.mean AS double precision)
      FROM {tabela} st
      JOIN {const.TBL_STATISTICS_META} m ON m.id = st.metadata_id
     WHERE m.statistic_id = :ent AND st.start_ts >= :lo AND st.start_ts < :hi
     ORDER BY st.start_ts
"""


_SQL_SOC_CINCO_MIN = _sql_soc(const.TBL_STATISTICS_SHORT_TERM)
_SQL_SOC_HORA = _sql_soc(const.TBL_STATISTICS)

# soma diaria (dia LOCAL) com o clamp em 0 por hora, igual ao que as horas do payload recebem
_SQL_DIARIO = _CTE_DELTAS + """
    SELECT sid, CAST((to_timestamp(ts) AT TIME ZONE :tz) AS date) AS dia, SUM(GREATEST(d, 0))
      FROM d WHERE ts >= :lo AND d IS NOT NULL
     GROUP BY sid, dia ORDER BY sid, dia
"""

# `state` da previsao, ultima linha entre 17 h e 22 h LOCAIS de cada dia (snapshot da noite)
_SQL_FC_STATE = f"""
    SELECT DISTINCT ON (dia) dia, v FROM (
        SELECT CAST((to_timestamp(st.start_ts) AT TIME ZONE :tz) AS date) AS dia,
               st.start_ts AS ts, CAST(st.state AS double precision) AS v,
               EXTRACT(hour FROM (to_timestamp(st.start_ts) AT TIME ZONE :tz)) AS hh
          FROM {const.TBL_STATISTICS} st
          JOIN {const.TBL_STATISTICS_META} m ON m.id = st.metadata_id
         WHERE m.statistic_id = :ent
           AND st.start_ts >= :lo AND st.start_ts < :hi
           AND st.state IS NOT NULL
    ) q WHERE hh >= 17 AND hh < 22
    ORDER BY dia, ts DESC
"""

# estimate10 / estimate dos atributos (JSON em texto), ultima linha 17-22 h locais
_SQL_FC_ATTRS = f"""
    SELECT DISTINCT ON (dia) dia, p10, p50 FROM (
        SELECT CAST((to_timestamp(s.last_updated_ts) AT TIME ZONE :tz) AS date) AS dia,
               s.last_updated_ts AS ts,
               EXTRACT(hour FROM (to_timestamp(s.last_updated_ts) AT TIME ZONE :tz)) AS hh,
               CAST(substring(a.shared_attrs from '"estimate10": ?(-?[0-9.]+)') AS double precision) AS p10,
               CAST(substring(a.shared_attrs from '"estimate": ?(-?[0-9.]+)') AS double precision) AS p50
          FROM {const.TBL_STATES} s
          JOIN {const.TBL_STATES_META} sm ON sm.metadata_id = s.metadata_id
          JOIN state_attributes a ON a.attributes_id = s.attributes_id
         WHERE sm.entity_id = :ent
           AND s.last_updated_ts >= :lo AND s.last_updated_ts < :hi
           AND a.shared_attrs ~ '"estimate10": ?-?[0-9.]+'
           AND a.shared_attrs ~ '"estimate": ?-?[0-9.]+'
    ) q WHERE hh >= 17 AND hh < 22
    ORDER BY dia, ts DESC
"""


def _epoch(day: dt.date, tz) -> float:
    return dt.datetime.combine(day, dt.time(0, 0), tz).timestamp()


def _montar_payload(d_from, n, hours, gaps, fc, util, contas, falhas, erro, ha, dias):
    cost, fixed, borrowed = custo_por_dia(contas, ha, dias)
    # dias sem registro de horas + dias sem nenhuma previsao gravada (origem "mediana")
    gap_fc = [d.isoformat() for d, f in zip(dias, fc) if f[2] == "mediana"]
    gaps = sorted(set(gaps) | set(gap_fc))
    return {
        "d0": d_from.isoformat(), "n": n,
        "h": [[round(x, 3) for x in linha] for linha in hours],
        "fc": fc, "util": util, "cost": cost, "fixed": fixed,
        "bills_used": contas_usadas(contas, dias) if cost is not None else [],
        "borrowed_days": borrowed, "gaps": gaps,
        "aviso_contas": aviso_contas(contas, erro, borrowed, n, falhas),
    }


async def fetch(hass, d_from: dt.date, d_to: dt.date) -> dict:
    """Dados do Planner de d_from a d_to (inclusive). SQL no executor do recorder; leitura do
    contas.json e montagem (CPU/arquivo) no executor geral."""
    from . import recorder_db
    from .energy_tree import async_get_tree

    tz = ZoneInfo(hass.config.time_zone)
    tree = await async_get_tree(hass)
    um = dt.timedelta(days=1)
    n = (d_to - d_from).days + 1
    dias = [d_from + dt.timedelta(k) for k in range(n)]

    # contas primeiro: o periodo delas define ate onde calibrar fg/fx contra o HA
    contas, falhas, erro = await hass.async_add_executor_job(ler_contas, const.BILLS_DIR)
    segs = _segmentos(contas)

    # entidades -> coluna (a ordem e' o contrato de `h`)
    col = {tree.GRID_IN: 0, tree.GRID_OUT: 1, tree.SOLAR: 2, tree.BATT_CHG: 3, tree.BATT_DIS: 4,
           const.BACKUP_ENTITIES[0]: 5, const.BACKUP_ENTITIES[1]: 5}
    ids = list(col)
    lo, hi = _epoch(d_from, tz), _epoch(d_to + um, tz)
    back = 86400  # ancora do lag: 1 dia antes da janela

    rows = await recorder_db.query(
        hass, _SQL_HORAS, {"ids": ids, "lo": lo, "hi": hi, "back": lo - back}, expanding=("ids",))
    hora_rows = [(col[sid], int(round((ts - lo) / 3600)), d) for sid, ts, d in rows if sid in col]
    agora_idx = int((dt.datetime.now(tz).timestamp() - lo) // 3600)
    hours, gaps = horas_de_deltas(hora_rows, d_from, n, ate_idx=agora_idx)

    # contexto diario: solar (ceu limpo do mes), rede (calibracao fg/fx) e previsao
    ctx_ini = d_from - dt.timedelta(days=_JANELA_CTX_DIAS)
    if segs:
        ctx_ini = min(ctx_ini, segs[0]["a"])
    ctx_ini = max(ctx_ini, dt.date.fromisoformat(const.MIN_DATE))
    ctx_fim = d_to
    clo, chi = _epoch(ctx_ini, tz), _epoch(ctx_fim + um, tz)
    diario = await recorder_db.query(
        hass, _SQL_DIARIO,
        {"ids": [tree.GRID_IN, tree.GRID_OUT, tree.SOLAR], "lo": clo, "hi": chi,
         "back": clo - back, "tz": hass.config.time_zone}, expanding=("ids",))
    solar_dia, ha = {}, {}
    for sid, dia, v in diario:
        if sid == tree.SOLAR:
            solar_dia[dia] = v or 0.0
        elif sid == tree.GRID_IN:
            ha.setdefault(dia, [0.0, 0.0])[0] = v or 0.0
        elif sid == tree.GRID_OUT:
            ha.setdefault(dia, [0.0, 0.0])[1] = v or 0.0
    ha = {d: (a, b) for d, (a, b) in ha.items()}

    # previsao: snapshot da noite de D-1 vale para D
    flo, fhi = _epoch(ctx_ini - um, tz), _epoch(d_to, tz)  # snapshots de ctx_ini-1 .. d_to-1
    pst = {"ent": const.FORECAST_ENTITY, "lo": flo, "hi": fhi, "tz": hass.config.time_zone}
    st_rows = await recorder_db.query(hass, _SQL_FC_STATE, pst)
    at_rows = await recorder_db.query(hass, _SQL_FC_ATTRS, pst)
    stat_rows = [(dia + um, v) for dia, v in st_rows]
    attr_rows = [(dia + um, a, b) for dia, a, b in at_rows]

    def _build():
        # dias sem nenhuma previsao dependem do mes; `previsoes` ja' cobre todos os dias pedidos
        fc = previsoes(stat_rows, attr_rows, solar_dia, dias)
        util = [int(dia_util(d)) for d in dias]
        return _montar_payload(d_from, n, hours, gaps, fc, util, contas, falhas, erro, ha, dias)

    return await hass.async_add_executor_job(_build)


def por_dia(rows, los, i_ts: int):
    """Separa `rows` (ordem livre) em um balde por dia. los = inicio (epoch) de cada dia, crescente."""
    baldes = [[] for _ in los]
    for r in rows:
        k = bisect.bisect_right(los, r[i_ts]) - 1
        if k >= 0 and r[i_ts] - los[k] < 86400:
            baldes[k].append(r)
    return baldes


def serie_soc(soc_rows, lo: float, minutos: int):
    """Curva de SOC de um dia: [[minuto desde 00:00, %]], cada ponto no meio da sua linha."""
    meio = minutos / 2
    out = []
    for ts, v in soc_rows:
        seg = ts - lo
        if v is None or not 0 <= seg < 86400:
            continue
        x = seg / 60 + meio
        out.append([int(x) if x == int(x) else x, round(float(v), 1)])
    return sorted(out)


# ate' aqui o periodo usa as linhas de 5 min; acima disso (ano), so' as de hoje
_MAX_DIAS_5MIN = 31


async def fetch_dias(hass, d_from: dt.date | None = None, d_to: dt.date | None = None) -> dict:
    """Dias como aconteceram (default hoje): {today, days: [{date, ate_min, fonte, slots[, soc]}]}.

    `soc` (a curva fina) so' vem quando o pedido e' de um dia.
    """
    from . import recorder_db
    from .energy_tree import async_get_tree

    tz = ZoneInfo(hass.config.time_zone)
    tree = await async_get_tree(hass)
    hoje = dt.datetime.now(tz).date()
    d_from = d_from or hoje
    d_to = min(d_to or d_from, hoje)
    dias = [d_from + dt.timedelta(k) for k in range((d_to - d_from).days + 1)]
    los = [_epoch(d, tz) for d in dias]
    fim = _epoch(d_to + dt.timedelta(days=1), tz)
    col = {tree.GRID_IN: 0, tree.GRID_OUT: 1, tree.SOLAR: 2, tree.BATT_CHG: 3, tree.BATT_DIS: 4}

    async def ler(sql, sql_soc, desde):
        """-> (linhas (coluna, ts, delta), linhas de SOC) de `desde` ate' o fim do periodo."""
        if desde >= fim:
            return [], []
        rows = await recorder_db.query(
            hass, sql, {"ids": list(col), "lo": desde, "hi": fim, "back": desde - 86400},
            expanding=("ids",))
        soc_rows = await recorder_db.query(
            hass, sql_soc, {"ent": const.BATTERY_SOC_ENTITY, "lo": desde, "hi": fim})
        return [(col[sid], ts, d) for sid, ts, d in rows if sid in col], soc_rows

    ini5 = d_from if len(dias) <= _MAX_DIAS_5MIN else max(d_from, hoje)
    linhas5, soc5 = await ler(_SQL_CINCO_MIN, _SQL_SOC_CINCO_MIN, _epoch(ini5, tz))
    curtos = list(zip(por_dia(linhas5, los, 1), por_dia(soc5, los, 0)))
    falta = any(d < hoje and cobertura(rows, lo, 5) < 48 * len(col)
                for d, lo, (rows, _) in zip(dias, los, curtos))
    linhas1, soc1 = await ler(_SQL_HORAS, _SQL_SOC_HORA, los[0]) if falta else ([], [])
    longos = list(zip(por_dia(linhas1, los, 1), por_dia(soc1, los, 0)))

    def montar():
        out = []
        for d, lo, curto, longo in zip(dias, los, curtos, longos):
            c, h = ((*slots_do_dia(rows, soc, lo, m), cobertura(rows, lo, m))
                    for (rows, soc), m in ((curto, 5), (longo, 60)))
            slots, ate, fonte = melhor_dia(c, h, d < hoje)
            dia = {"date": d.isoformat(), "ate_min": ate, "fonte": fonte,
                   "slots": [None if s is None else [None if x is None else round(x, 4) for x in s]
                             for s in slots]}
            if len(dias) == 1:
                usado, m = (longo, 60) if fonte == "1h" else (curto, 5)
                dia["soc"] = serie_soc(usado[1], lo, m)
            out.append(dia)
        return out

    return {"today": hoje.isoformat(), "days": await hass.async_add_executor_job(montar)}
