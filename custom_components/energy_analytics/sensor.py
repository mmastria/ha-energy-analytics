"""Plataforma sensor: piso de SOC e fase da descarga calculados pelo controle do Planner."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .control import SIGNAL_CONTROL, async_get_controller
from .entity_base import DEVICE_INFO

FASES = ["dia", "noite", "sem_dados"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    ctl = async_get_controller(hass)
    async_add_entities([PisoSoc(ctl), FaseDescarga(ctl)])


class _Base(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_info = DEVICE_INFO

    def __init__(self, ctl) -> None:
        self._ctl = ctl

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_CONTROL, self.async_write_ha_state))


class PisoSoc(_Base):
    _attr_name = "Piso SOC"
    _attr_unique_id = "planner_piso_soc"
    _attr_native_unit_of_measurement = "%"

    @property
    def native_value(self):
        return self._ctl.estado.get("piso")

    @property
    def extra_state_attributes(self):
        e = self._ctl.estado
        return {"fase": e.get("fase"), "sd_hoje": e.get("sd_hoje"), "sd_amanha": e.get("sd_amanha"),
                "calculado_em": e.get("calculado_em")}


class FaseDescarga(_Base):
    _attr_name = "Fase descarga"
    _attr_unique_id = "planner_fase_descarga"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = FASES

    @property
    def native_value(self):
        return self._ctl.estado.get("fase")
