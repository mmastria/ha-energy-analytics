"""Payback descontado pela inflacao do investimento fotovoltaico, mes a mes (aba Contas EDP).

Os valores investidos NAO ficam no codigo: vem de `investimento.json`, na pasta das contas
(`{"data": "AAAA-MM", "geracao": R$, "armazenamento": R$}`). Sem o arquivo nao ha' colunas.

Economia do mes = conta SEM o sistema - conta paga. A conta sem o sistema cobra, na tarifa do mes,
o consumo da casa = rede da conta + autoconsumo (geracao + descarga - carga - injecao da conta).
Investimento e economia acumulada sao corrigidos pelo IPCA (BCB 433); a economia paga primeiro a
geracao e o que sobra, o armazenamento. Funcoes puras no topo; imports do HA dentro de `fetch`.
"""
from __future__ import annotations

import datetime as dt
import json
import os

ARQUIVO = "investimento.json"
ARQUIVO_IPCA = "ipca.json"            # ultimo IPCA obtido, para quando o BCB nao responder
SISTEMAS = ("geracao", "armazenamento")
HORIZONTE = 480                       # meses de projecao; alem disso, "nao se paga"
SGS_IPCA = 433


def seguinte(ref: str) -> str:
    a, m = int(ref[:4]), int(ref[5:7])
    return f"{a + m // 12:04d}-{m % 12 + 1:02d}"


def meses_entre(de: str, ate: str) -> int:
    return (int(ate[:4]) - int(de[:4])) * 12 + int(ate[5:7]) - int(de[5:7])


def conta_sem_sistema(conta: dict, gerado: float, carga: float, descarga: float):
    """(R$ da conta sem o sistema, kWh que a casa consumiu) ou None se faltar dado."""
    try:
        rede, total = float(conta["consumo_kwh"]), float(conta["total"])
        t, v = conta["tarifas"], conta["valores"]
        preco = float(t["te_com_tributos"]) + float(t["tusd_com_tributos"])
        bandeira = float(v.get("bandeira") or 0) / rede if rede > 0 else 0.0
        energia = sum(float(v.get(k) or 0) for k in ("consumo", "injecao", "bandeira", "bandeira_injetada"))
        injetado = float(conta.get("injetado_mes_kwh") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    casa = rede + max(0.0, gerado + descarga - carga - injetado)
    return casa * (preco + bandeira) + (total - energia), casa


def repartir(inv: dict, economia: float) -> dict:
    """{sistema: (economia que lhe cabe, quanto falta)}: a geracao primeiro, o resto adiante."""
    g, a = SISTEMAS
    parte = {g: min(economia, inv[g])}
    parte[a] = economia - parte[g]
    return {s: (parte[s], max(0.0, inv[s] - parte[s])) for s in SISTEMAS}


def prever(ref: str, inv: dict, acumulada: float, economia: float, inflacao: float) -> dict:
    """{sistema: 'AAAA-MM' em que o que falta zera, ou None}. A economia cresce com a inflacao."""
    inv = dict(inv)
    saida = {s: None for s in SISTEMAS}
    for _ in range(HORIZONTE):
        if economia <= 0:
            break
        ref, economia = seguinte(ref), economia * (1 + inflacao)
        for s in SISTEMAS:
            inv[s] *= 1 + inflacao
        acumulada = acumulada * (1 + inflacao) + economia
        for s, (_parte, falta) in repartir(inv, acumulada).items():
            if saida[s] is None and falta <= 0.005:
                saida[s] = ref
        if all(saida.values()):
            break
    return saida


def calcular(inv: dict, contas: list, medidas: dict, ipca: dict) -> dict:
    """{referencia: linha}. `medidas` = {ref: (gerado, carga, descarga)} em kWh; IPCA em fracao.

    Comeca no mes de `inv['data']` e para no primeiro mes sem conta, indice ou medida depois de o
    sistema ter comecado a gerar (um buraco estragaria o acumulado)."""
    base = inv["data"]
    corrigido = {s: float(inv[s]) for s in SISTEMAS}
    por_mes = {c["referencia"]: c for c in contas}
    # o mes do investimento e' o ponto de partida: nada corrigido nem economizado
    inicio = {"sem_fv": None, "casa_kwh": None, "economia": None, "acumulada": None,
              "acumulada_ipca": None}
    for s in SISTEMAS:
        inicio[s] = {"corrigido": corrigido[s], "econ": 0.0, "falta": corrigido[s], "previsao": None}
    acumulada, eco_ipca, historico, linhas = 0.0, 0.0, [], {base: inicio}
    ref = base
    while True:
        ref = seguinte(ref)
        conta = por_mes.get(ref)
        # o IPCA do mes sai no dia ~10 do mes seguinte: ate' la', a conta nova usa a media dos 12
        # ultimos publicados e a linha fica marcada como provisoria (tudo e' recalculado a cada leitura)
        provisorio = ref not in ipca
        if provisorio and (not conta or not ipca or ref < max(ipca)):
            break
        m = medidas.get(ref)
        calc = conta_sem_sistema(conta, *m) if conta and m and m[0] > 0 else None
        if calc is None:
            if historico or not conta:
                break
            sem, casa, economia = None, None, 0.0       # antes de o sistema gerar: so' corrige
        else:
            sem, casa = calc
            economia = sem - float(conta["total"])
            historico.append(economia)
        ultimos = [ipca[r] for r in sorted(ipca)[-12:]]
        i = sum(ultimos) / len(ultimos) if provisorio else ipca[ref]
        for s in SISTEMAS:
            corrigido[s] *= 1 + i
        acumulada += economia
        eco_ipca = eco_ipca * (1 + i) + economia
        prev = {s: None for s in SISTEMAS}
        if historico:
            janela = historico[-12:]
            ult = [r for r in sorted(ipca) if r <= ref][-12:]
            prev = prever(ref, corrigido, eco_ipca, sum(janela) / len(janela),
                          sum(ipca[r] for r in ult) / len(ult))
        linha = {"sem_fv": sem, "casa_kwh": casa, "economia": None if sem is None else economia,
                 "acumulada": acumulada, "acumulada_ipca": eco_ipca, "ipca_provisorio": provisorio}
        for s, (econ, falta) in repartir(corrigido, eco_ipca).items():
            linha[s] = {"corrigido": corrigido[s], "econ": econ, "falta": falta, "previsao": prev[s]}
        linhas[ref] = linha
    return linhas


def ler_investimento(pasta: str):
    """(dict, erro). (None, None) se o arquivo nao existe. Sincrona."""
    caminho = os.path.join(pasta, ARQUIVO)
    if not os.path.isfile(caminho):
        return None, None
    try:
        with open(caminho, encoding="utf-8") as f:
            d = json.load(f)
        dt.date.fromisoformat(d["data"] + "-01")
        for s in SISTEMAS:
            d[s] = float(d[s])
    except (OSError, ValueError, KeyError, TypeError) as err:
        return None, f"{ARQUIVO}: {err!r}"
    return d, None


def aviso_parada(contas: list, linhas: dict):
    """Texto quando ha' conta mais nova que o fim do calculo, ou None."""
    refs = [c["referencia"] for c in contas]
    if not refs or not linhas or max(refs) <= max(linhas):
        return None
    ref = seguinte(max(linhas))
    return (f"O payback parou antes de {ref[5:]}/{ref[:4]}: falta a conta desse mes, a geracao no HA "
            "ou algum valor na fatura.")


def guardar_ipca(pasta: str, ipca: dict) -> None:
    """Grava o ultimo IPCA obtido (.tmp + os.replace). Sincrona; falha de disco e' ignorada."""
    destino = os.path.join(pasta, ARQUIVO_IPCA)
    try:
        with open(destino + ".tmp", "w", encoding="utf-8") as f:
            json.dump(ipca, f)
        os.replace(destino + ".tmp", destino)
    except OSError:
        pass


def ler_ipca(pasta: str) -> dict:
    """IPCA guardado, ou {}. Sincrona."""
    try:
        with open(os.path.join(pasta, ARQUIVO_IPCA), encoding="utf-8") as f:
            return {str(k): float(v) for k, v in json.load(f).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def ler_sgs(linhas: list) -> dict:
    """Resposta da API SGS do Banco Central -> {'AAAA-MM': fracao}."""
    return {f"{x['data'][6:]}-{x['data'][3:5]}": float(x["valor"]) / 100 for x in linhas}


async def _indices(hass, inicio: str) -> dict:
    """IPCA mensal do BCB, com cache de 12 h (so' sai o pedido de uma serie publica)."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from .const import BILLS_DIR

    agora = dt.datetime.now()
    cache = hass.data.get("energy_analytics_sgs")
    if cache and cache[0] == inicio and agora - cache[1] < dt.timedelta(hours=12):
        return cache[2]
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{SGS_IPCA}/dados"
    params = {"formato": "json", "dataInicial": f"01/{inicio[5:7]}/{inicio[:4]}",
              "dataFinal": agora.strftime("%d/%m/%Y")}
    try:
        async with async_get_clientsession(hass).get(url, params=params, timeout=20) as resp:
            resp.raise_for_status()
            saida = ler_sgs(await resp.json(content_type=None))
    except Exception:  # noqa: BLE001 - BCB fora do ar: usa o ultimo guardado e tenta de novo depois
        guardado = await hass.async_add_executor_job(ler_ipca, BILLS_DIR)
        if not guardado:
            raise
        return guardado
    await hass.async_add_executor_job(guardar_ipca, BILLS_DIR, saida)
    hass.data["energy_analytics_sgs"] = (inicio, agora, saida)
    return saida


async def fetch(hass, contas: list, inv: dict) -> dict:
    """Le a geracao e a bateria do HA, o IPCA do BCB e calcula."""
    from zoneinfo import ZoneInfo

    from .bills_ha import Serie
    from .energy_tree import async_get_tree
    from .planner_data import _SQL_HORAS
    from .recorder_db import query

    ipca = await _indices(hass, inv["data"])
    tree = await async_get_tree(hass)
    tz = ZoneInfo(hass.config.time_zone)

    def epoca(d: str) -> float:               # meio-dia: a conta nao traz a hora da leitura
        return dt.datetime.combine(dt.date.fromisoformat(d), dt.time(12, 0), tz).timestamp()

    lo = dt.datetime.fromisoformat(inv["data"] + "-01").replace(tzinfo=tz).timestamp()
    ids = [tree.SOLAR, tree.BATT_CHG, tree.BATT_DIS]
    linhas = await query(hass, _SQL_HORAS, {
        "ids": ids, "lo": lo, "back": lo - 30 * 86400, "hi": dt.datetime.now(tz).timestamp()},
        expanding=("ids",))

    def _calcular():
        por = {i: [] for i in ids}
        for sid, ts, d in linhas:
            por[sid].append((float(ts), d))
        series = [Serie(por[i]) for i in ids]
        medidas = {}
        for c in contas:
            p = c.get("periodo") or {}
            if p.get("inicio") and p.get("fim"):
                a, z = epoca(p["inicio"]), epoca(p["fim"])
                medidas[c["referencia"]] = tuple(s.antes(z) - s.antes(a) for s in series)
        return calcular(inv, contas, medidas, ipca)

    return await hass.async_add_executor_job(_calcular)
