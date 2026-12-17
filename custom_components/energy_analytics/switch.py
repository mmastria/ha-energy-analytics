"""Plataforma switch: regras booleanas do Planner."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .entity_base import RuleEntity
from .rules import RULES, async_aplicar, async_get_rules


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    store = await async_get_rules(hass)
    async_add_entities(RuleSwitch(store, s) for s in RULES if s.kind == "switch")


class RuleSwitch(RuleEntity, SwitchEntity):
    @property
    def is_on(self) -> bool:
        return bool(self._valor)

    async def async_turn_on(self, **kwargs) -> None:
        await async_aplicar(self.hass, {self._spec.key: True})

    async def async_turn_off(self, **kwargs) -> None:
        await async_aplicar(self.hass, {self._spec.key: False})
