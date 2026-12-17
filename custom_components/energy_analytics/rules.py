"""Regras da bateria (Planner): tabela, validacao, store e aplicacao.

A parte pura (RULES, RuleSpec, validar, defaults) nao importa o homeassistant, para rodar nos
testes sob `uv run`. Tudo que precisa do HA importa dentro da funcao/metodo.
O store e' a unica fonte dos valores; as entidades number/switch so' o espelham.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

STORE_KEY = "energy_analytics.planner"
STORE_VERSION = 1
SIGNAL_UPDATED = "energy_analytics_planner_updated"
_DOMAIN = "energy_analytics"  # = const.DOMAIN (sem import relativo: o modulo roda nos testes)
_HASS_KEY = "planner_rules"  # em hass.data["energy_analytics"]
ERRO_MIN_META = "SOC mínimo precisa ficar abaixo do SOC meta"


@dataclass(frozen=True)
class RuleSpec:
    key: str
    kind: str  # "number" | "switch"
    default: float | bool
    min: float | None
    max: float | None
    step: float | None
    unit: str | None


def _n(key, default, mn, mx, step, unit=None):
    return RuleSpec(key, "number", default, mn, mx, step, unit)


# Tabela 5.3 do spec, na ordem.
RULES: tuple[RuleSpec, ...] = (
    _n("soc_meta", 95, 50, 100, 1, "%"),
    _n("soc_minimo", 5, 0, 50, 1, "%"),
    _n("capacidade", 10, 1, 30, 0.5, "kWh"),
    _n("eficiencia_bateria", 95.7, 80, 100, 0.1, "%"),
    _n("eficiencia_inversor", 90.2, 80, 100, 0.1, "%"),
    _n("potencia_maxima", 5, 1, 10, 0.5, "kW"),
    _n("inicio_descarga", 18, 17, 23, 1, "h"),
    _n("p10_noite", 75, 0, 100, 1, "%"),
    _n("folga_noite", 20, 0, 100, 1, "%"),
    _n("p10_dia", 50, 0, 100, 1, "%"),
    _n("folga_dia", 0, 0, 100, 1, "%"),
    RuleSpec("correcao_geracao_real", "switch", True, None, None, None, None),
    _n("fator_fora_ponta", 0.830, 0.3, 2, 0.001),
    _n("fator_intermediario", 1.155, 0.3, 3, 0.001),
    _n("fator_ponta", 1.713, 0.3, 4, 0.001),
    _n("fator_credito", 0.702, 0, 2, 0.001),
)

BY_KEY: dict[str, RuleSpec] = {r.key: r for r in RULES}

# Nome das entidades. has_entity_name=False: o entity_id sai do nome, entao o slug do nome precisa
# ser exatamente planner_<key> (garantido por teste).
ROTULOS: dict[str, str] = {
    "soc_meta": "Planner SOC meta",
    "soc_minimo": "Planner SOC mínimo",
    "capacidade": "Planner capacidade",
    "eficiencia_bateria": "Planner eficiência bateria",
    "eficiencia_inversor": "Planner eficiência inversor",
    "potencia_maxima": "Planner potência máxima",
    "inicio_descarga": "Planner início descarga",
    "p10_noite": "Planner P10 noite",
    "folga_noite": "Planner folga noite",
    "p10_dia": "Planner P10 dia",
    "folga_dia": "Planner folga dia",
    "correcao_geracao_real": "Planner correção geração real",
    "fator_fora_ponta": "Planner fator fora ponta",
    "fator_intermediario": "Planner fator intermediário",
    "fator_ponta": "Planner fator ponta",
    "fator_credito": "Planner fator crédito",
}


class RulesError(ValueError):
    def __init__(self, erros: list[str]):
        super().__init__("; ".join(erros))
        self.erros = erros


def defaults() -> dict[str, float | bool]:
    return {r.key: r.default for r in RULES}


def validar(valores: dict) -> list[str]:
    """Erros de `valores` (pode ser parcial; o que falta vale o padrao). Vazio = ok."""
    erros: list[str] = []
    for key, v in valores.items():
        spec = BY_KEY.get(key)
        if spec is None:
            erros.append(f"Regra desconhecida: {key}")
        elif spec.kind == "switch":
            if not isinstance(v, bool):
                erros.append(f"{key}: precisa ser verdadeiro ou falso")
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            erros.append(f"{key}: precisa ser um número")
        elif not spec.min <= v <= spec.max:
            erros.append(f"{key}: fora da faixa ({spec.min} a {spec.max})")
    meta = valores.get("soc_meta", BY_KEY["soc_meta"].default)
    minimo = valores.get("soc_minimo", BY_KEY["soc_minimo"].default)
    if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (meta, minimo)) and minimo >= meta:
        erros.append(ERRO_MIN_META)
    return erros


class RulesStore:
    """Persistencia (Store do HA) + valores em memoria. Importa o HA so' no __init__."""

    def __init__(self, hass: "HomeAssistant") -> None:
        from homeassistant.helpers.storage import Store

        self._store = Store(hass, STORE_VERSION, STORE_KEY)
        self.valores: dict[str, float | bool] = defaults()
        self.aplicado_em: str | None = None
        self._lock = asyncio.Lock()
        self._loaded = False

    async def async_ensure_loaded(self) -> None:
        """Carrega do disco uma unica vez, mesmo com chamadas concorrentes."""
        async with self._lock:
            if not self._loaded:
                await self.async_load()
                self._loaded = True

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if not isinstance(data, dict):
            return
        salvos = data.get("valores")
        if isinstance(salvos, dict):
            validos = {k: v for k, v in salvos.items() if k in BY_KEY}
            mesclado = {**defaults(), **validos}
            if not validar(mesclado):
                self.valores = mesclado
        self.aplicado_em = data.get("aplicado_em")

    async def async_save(self) -> None:
        await self._store.async_save({"valores": self.valores, "aplicado_em": self.aplicado_em})


async def async_get_rules(hass: "HomeAssistant") -> RulesStore:
    """Store unico por instancia do HA. Registrado em hass.data ANTES de qualquer await (sem
    corrida entre plataformas) e carregado uma so' vez. Sobrevive ao reload da entry: esta em
    memoria e e' gravado a cada aplicacao, entao nunca fica obsoleto."""
    dom = hass.data.setdefault(_DOMAIN, {})
    store = dom.get(_HASS_KEY)
    if store is None:
        store = dom[_HASS_KEY] = RulesStore(hass)
    await store.async_ensure_loaded()
    return store


async def async_aplicar(hass: "HomeAssistant", valores: dict) -> str:
    """Caminho unico de escrita das regras (WS e number/switch). Devolve `aplicado_em` (ISO).

    `valores` pode ser parcial: o que falta fica como esta. Invalido -> RulesError, nada gravado.
    """
    from homeassistant.helpers.dispatcher import async_dispatcher_send

    store = await async_get_rules(hass)
    novos = {**store.valores, **valores}
    erros = validar(novos)
    if erros:
        raise RulesError(list(dict.fromkeys(erros)))
    store.valores = novos
    store.aplicado_em = datetime.now(timezone.utc).isoformat(timespec="seconds")
    await store.async_save()
    async_dispatcher_send(hass, SIGNAL_UPDATED)
    return store.aplicado_em
