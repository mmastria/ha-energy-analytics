"""Base comum das entidades de regra (number/switch): espelham o RulesStore."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity, EntityCategory

from .const import DOMAIN
from .rules import ROTULOS, SIGNAL_UPDATED, RuleSpec, RulesStore

DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, "planner")},
    name="Planner",
    manufacturer="Energy Analytics",
)


class RuleEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_device_info = DEVICE_INFO

    def __init__(self, store: RulesStore, spec: RuleSpec) -> None:
        self._store = store
        self._spec = spec
        self._attr_unique_id = f"planner_{spec.key}"
        self._attr_name = ROTULOS[spec.key]

    @property
    def _valor(self):
        return self._store.valores[self._spec.key]

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self.async_write_ha_state)
        )
