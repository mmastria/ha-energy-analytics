"""Controle da bateria (Planner): calcula o piso de descarga hora a hora e o publica em sensores.

A conta e' `control_calc` (porte do simulador). Aqui so' o ciclo: perfil de consumo do historico
(recorder, 1x por dia), previsao Solcast (estados), regras (Store) e o relogio. Quem aplica o piso
no inversor e' a automacao "Planner / Aplica Controle da Bateria"; esta integracao so' calcula.
"""
from __future__ import annotations

import datetime as dt
import logging
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.util import dt as dt_util

from . import control_calc, planner_data
from .const import DOMAIN
from .rules import SIGNAL_UPDATED, RulesStore

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)
SIGNAL_CONTROL = "energy_analytics_planner_control"
FORECAST_TODAY = "sensor.solcast_pv_forecast_forecast_today"
FORECAST_TOMORROW = "sensor.solcast_pv_forecast_forecast_tomorrow"
JANELA_DIAS = 365
_HASS_KEY = "planner_control"


def _previsao(hass: HomeAssistant, entity_id: str):
    """(p10, p50) em kWh do dia, ou None se o Solcast nao informa."""
    st = hass.states.get(entity_id)
    if st is None:
        return None
    try:
        return float(st.attributes["estimate10"]), float(st.attributes["estimate"])
    except (KeyError, TypeError, ValueError):
        return None


class Controller:
    def __init__(self, hass: HomeAssistant, store: RulesStore) -> None:
        self.hass, self.store = hass, store
        self._hist = None            # (d0, h): historico horario do planner_data
        self._perfil = None          # perfil por mes, calculado com a eficiencia do inversor abaixo
        self._perfil_ei = None
        self.estado: dict = {"piso": None, "fase": "sem_dados"}

    # --- perfil -------------------------------------------------------------------------------
    async def async_refresh_historico(self, *_) -> None:
        ate = dt_util.now().date() - dt.timedelta(days=1)
        de = ate - dt.timedelta(days=JANELA_DIAS - 1)
        try:
            dados = await planner_data.fetch(self.hass, de, ate)
        except Exception:  # recorder ainda subindo, SQL: tenta de novo na proxima hora
            _LOGGER.warning("Planner: historico indisponivel; mantendo o perfil anterior", exc_info=True)
            return
        self._hist = (dados["d0"], dados["h"])
        self._perfil = None
        await self._async_garante_perfil()
        self.async_update()

    async def _async_garante_perfil(self) -> None:
        ei = self.store.valores["eficiencia_inversor"] / 100
        if self._hist is None or (self._perfil is not None and self._perfil_ei == ei):
            return
        d0, h = self._hist
        self._perfil = await self.hass.async_add_executor_job(control_calc.perfil_de_horas, d0, h, ei)
        self._perfil_ei = ei

    # --- calculo ------------------------------------------------------------------------------
    @callback
    def async_update(self, *_) -> None:
        agora = dt_util.now()
        if self._perfil is None:
            novo = {"piso": None, "fase": "sem_dados", "sd_hoje": None, "sd_amanha": None}
        else:
            r = control_calc.piso(agora, self.store.valores, self._perfil,
                                  _previsao(self.hass, FORECAST_TODAY), _previsao(self.hass, FORECAST_TOMORROW))
            r["piso"] = control_calc.piso_arredondado(r["piso"])
            novo = r
        novo["calculado_em"] = agora.isoformat(timespec="seconds")
        self.estado = novo
        async_dispatcher_send(self.hass, SIGNAL_CONTROL)

    @callback
    def _on_regras(self) -> None:
        self.hass.async_create_task(self._async_apos_regras())

    async def _async_apos_regras(self) -> None:
        await self._async_garante_perfil()
        self.async_update()

    # --- ciclo de vida ------------------------------------------------------------------------
    @callback
    def async_start(self, entry: "ConfigEntry") -> None:
        hass = self.hass
        entry.async_on_unload(async_track_time_change(hass, self.async_update, minute=0, second=10))
        entry.async_on_unload(async_track_time_change(hass, self.async_refresh_historico, hour=3, minute=40, second=0))
        entry.async_on_unload(async_track_state_change_event(
            hass, [FORECAST_TODAY, FORECAST_TOMORROW], self.async_update))
        entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATED, self._on_regras))
        entry.async_create_background_task(hass, self.async_refresh_historico(), "energy_analytics_planner_historico")


def async_get_controller(hass: HomeAssistant) -> Controller | None:
    return hass.data.get(DOMAIN, {}).get(_HASS_KEY)


async def async_setup_control(hass: HomeAssistant, entry: "ConfigEntry", store: RulesStore) -> Controller:
    ctl = Controller(hass, store)
    hass.data.setdefault(DOMAIN, {})[_HASS_KEY] = ctl
    ctl.async_start(entry)
    return ctl
