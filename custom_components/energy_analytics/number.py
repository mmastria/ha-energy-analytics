"""Plataforma number: regras numericas do Planner."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .entity_base import RuleEntity
from .rules import RULES, async_aplicar, async_get_rules


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    store = await async_get_rules(hass)
    async_add_entities(RuleNumber(store, s) for s in RULES if s.kind == "number")


class RuleNumber(RuleEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, store, spec) -> None:
        super().__init__(store, spec)
        self._attr_native_min_value = spec.min
        self._attr_native_max_value = spec.max
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit

    @property
    def native_value(self) -> float:
        return self._valor

    async def async_set_native_value(self, value: float) -> None:
        # Mesmo caminho do "Aplicar" do painel: valida, grava, atualiza todas as entidades.
        # RulesError e' ValueError; o HA a mostra ao usuario como erro do servico.
        await async_aplicar(self.hass, {self._spec.key: value})
