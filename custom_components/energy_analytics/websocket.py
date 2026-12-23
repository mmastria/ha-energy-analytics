"""API do painel: comandos WebSocket (substituem as rotas Flask `/api/*`).

WebSocket em vez de `HomeAssistantView` porque o painel ja roda dentro de uma sessao autenticada
do frontend: sem Bearer token no fetch, sem CORS, sem token expirando no meio da sessao.
"""
from __future__ import annotations

import datetime as dt

import aiohttp
import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from . import bills_api, bills_ha, planner_data, roi, rules, series, tree as tree_mod
from .const import BILLS_DIR, CONF_MAX_DAYS, DEFAULT_MAX_DAYS, DOMAIN, MIN_DATE, PLANNER_MAX_DAYS
from .energy_tree import async_get_tree


def _max_days(hass: HomeAssistant) -> int:
    # O NumberSelector do options flow devolve float; o teto e' contagem de dias.
    return int(hass.data.get(DOMAIN, {}).get(CONF_MAX_DAYS) or DEFAULT_MAX_DAYS)


@callback
def async_register(hass: HomeAssistant) -> None:
    """Registra os comandos. Re-registrar sobrescreve o handler — seguro no reload."""
    websocket_api.async_register_command(hass, ws_tree)
    websocket_api.async_register_command(hass, ws_series)
    for cmd in (ws_planner_data, ws_planner_days, ws_planner_rules, ws_planner_apply,
                ws_bills, ws_bills_ha, ws_bills_roi, ws_bills_scan, ws_bill_confirm):
        websocket_api.async_register_command(hass, cmd)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/tree"})
@websocket_api.async_response
async def ws_tree(hass: HomeAssistant, connection, msg) -> None:
    """Arvore do Energy Dashboard + fontes + limites de data do painel."""
    try:
        tree = await async_get_tree(hass)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "energy_not_configured", str(err))
        return
    connection.send_result(msg["id"], {
        "nodes": tree_mod.nodes(hass, tree),
        "sources": series.source_options(),
        "max_days": _max_days(hass),
        "min_date": MIN_DATE,
        "today": dt_util.now().date().isoformat(),
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/series",
    vol.Required("entities"): [str],
    vol.Required("from"): str,
    vol.Required("to"): str,
    vol.Optional("source", default="states"): str,
    vol.Optional("degree", default="auto"): str,
})
@websocket_api.async_response
async def ws_series(hass: HomeAssistant, connection, msg) -> None:
    """Series por (entidade, dia) + regressao. Mesmo payload do antigo `GET /api/series`."""
    try:
        d_from = dt.date.fromisoformat(msg["from"])
        d_to = dt.date.fromisoformat(msg["to"])
    except ValueError:
        connection.send_error(msg["id"], "invalid_date", "data invalida (YYYY-MM-DD)")
        return
    try:
        tree = await async_get_tree(hass)
        result = await series.fetch(hass, tree, msg["entities"], d_from, d_to,
                                    msg["source"], msg["degree"],
                                    max_days=_max_days(hass))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_request", str(err))
        return
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "energy_not_configured", str(err))
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/planner_data",
    vol.Required("from"): str,
    vol.Required("to"): str,
})
@websocket_api.async_response
async def ws_planner_data(hass: HomeAssistant, connection, msg) -> None:
    """Dados do Planner (horas, previsao, dias uteis, custo). Teto proprio (PLANNER_MAX_DAYS), nao o `max_days` das opcoes."""
    try:
        d_from = dt.date.fromisoformat(msg["from"])
        d_to = dt.date.fromisoformat(msg["to"])
    except ValueError:
        connection.send_error(msg["id"], "invalid_date", "data invalida (YYYY-MM-DD)")
        return
    if d_to < d_from:
        d_from, d_to = d_to, d_from
    ndays = (d_to - d_from).days + 1
    if ndays > PLANNER_MAX_DAYS:
        connection.send_error(msg["id"], "invalid_request",
                              f"intervalo de {ndays} dias excede o limite de {PLANNER_MAX_DAYS}")
        return
    try:
        result = await planner_data.fetch(hass, d_from, d_to)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_request", str(err))
        return
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "energy_not_configured", str(err))
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/planner_days",
    vol.Optional("from"): str,
    vol.Optional("to"): str,
})
@websocket_api.async_response
async def ws_planner_days(hass: HomeAssistant, connection, msg) -> None:
    """Dias como aconteceram, em slots de 30 min (aba Acompanhamento: dia, mes ou ano)."""
    try:
        d_from = dt.date.fromisoformat(msg["from"]) if msg.get("from") else None
        d_to = dt.date.fromisoformat(msg["to"]) if msg.get("to") else d_from
    except ValueError:
        connection.send_error(msg["id"], "invalid_date", "data invalida (YYYY-MM-DD)")
        return
    if d_from and (d_to < d_from or (d_to - d_from).days > 366):
        connection.send_error(msg["id"], "invalid_range", "periodo invalido (maximo de um ano)")
        return
    try:
        result = await planner_data.fetch_dias(hass, d_from, d_to)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "energy_not_configured", str(err))
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/planner_rules"})
@websocket_api.async_response
async def ws_planner_rules(hass: HomeAssistant, connection, msg) -> None:
    """Valores atuais das regras (store) + a tabela (limites) para a UI."""
    store = await rules.async_get_rules(hass)
    connection.send_result(msg["id"], {
        "valores": dict(store.valores),
        "aplicado_em": store.aplicado_em,
        "tabela": [{"key": r.key, "kind": r.kind, "default": r.default, "min": r.min,
                    "max": r.max, "step": r.step, "unit": r.unit} for r in rules.RULES],
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/planner_apply",
    vol.Required("valores"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_planner_apply(hass: HomeAssistant, connection, msg) -> None:
    """Aplica as regras (mesmo caminho das entidades number/switch). Invalido -> `invalid_rules`."""
    try:
        aplicado_em = await rules.async_aplicar(hass, msg["valores"])
    except rules.RulesError as err:
        # send_error nao aceita campos extras: monta a mensagem de erro com a lista em `erros`.
        connection.send_message({
            "id": msg["id"], "type": "result", "success": False,
            "error": {"code": "invalid_rules", "message": "; ".join(err.erros),
                      "erros": list(err.erros)},
        })
        return
    store = await rules.async_get_rules(hass)
    connection.send_result(msg["id"], {"aplicado_em": aplicado_em, "valores": dict(store.valores)})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/bills"})
@websocket_api.async_response
async def ws_bills(hass: HomeAssistant, connection, msg) -> None:
    """Contas do `contas.json` (sem instalacao/nota fiscal). Arquivo ausente/ruim nao e' erro."""
    contas, falhas, erro = await hass.async_add_executor_job(planner_data.ler_contas, BILLS_DIR)
    contas = await hass.async_add_executor_job(
        bills_api.marcar_pdfs, BILLS_DIR, bills_api.resumo_contas(contas))
    connection.send_result(msg["id"], {"contas": contas, "falhas": falhas, "erro": erro})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/bills_ha"})
@websocket_api.async_response
async def ws_bills_ha(hass: HomeAssistant, connection, msg) -> None:
    """Rede medida pelo HA nos periodos das contas (hora da leitura ajustada; ver bills_ha)."""
    contas, _falhas, _erro = await hass.async_add_executor_job(planner_data.ler_contas, BILLS_DIR)
    try:
        periodos = await bills_ha.fetch(hass, contas)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "energy_not_configured", str(err))
        return
    connection.send_result(msg["id"], {"periodos": periodos})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/bills_roi"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_bills_roi(hass: HomeAssistant, connection, msg) -> None:
    """Retorno do investimento (ver roi); `linhas` vazio sem investimento.json."""
    inv, erro = await hass.async_add_executor_job(roi.ler_investimento, BILLS_DIR)
    if inv is None:
        connection.send_result(msg["id"], {"investimento": None, "linhas": {}, "erro": erro})
        return
    contas, _falhas, _erro = await hass.async_add_executor_job(planner_data.ler_contas, BILLS_DIR)
    try:
        linhas = await roi.fetch(hass, contas, inv)
    except (HomeAssistantError, aiohttp.ClientError, TimeoutError, ValueError) as err:
        connection.send_error(msg["id"], "roi_indisponivel", str(err) or type(err).__name__)
        return
    connection.send_result(msg["id"], {"investimento": inv, "linhas": linhas, "erro": roi.aviso_parada(contas, linhas)})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/bills_scan"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_bills_scan(hass: HomeAssistant, connection, msg) -> None:
    """Relê a pasta das contas, regrava o indice e notifica (mesmo que o servico `ler_contas`)."""
    try:
        res = await bills_api.async_ler_contas(hass)
    except Exception as err:  # noqa: BLE001 - texto amigavel; nunca a mensagem do erro
        connection.send_error(msg["id"], "bills_unavailable", bills_api.descrever_erro_pasta(err))
        return
    connection.send_result(msg["id"], {
        "lidas_agora": res.get("lidas_agora", []), "falhas": res.get("falhas", []),
        "total": len(res.get("contas", []))})


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/bill_confirm",
    vol.Required("referencia"): vol.Match(r"^\d{4}-(0[1-9]|1[0-2])$"),
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_bill_confirm(hass: HomeAssistant, connection, msg) -> None:
    """Marca a conta como conferida pelo usuario (`confirmada: true`)."""
    if not await bills_api.async_confirmar(hass, msg["referencia"]):
        connection.send_error(msg["id"], "not_found", "conta nao encontrada no contas.json")
        return
    connection.send_result(msg["id"], {"referencia": msg["referencia"], "confirmada": True})
