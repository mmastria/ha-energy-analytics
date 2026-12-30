"""Constantes da integracao Energy Analytics."""

DOMAIN = "energy_analytics"

# Painel na sidebar
PANEL_URL = "energy-analytics"
PANEL_TITLE = "Energy Analytics"
PANEL_ICON = "mdi:chart-bell-curve-cumulative"
PANEL_ELEMENT = "energy-analytics-panel"
STATIC_URL = "/energy_analytics_static"
# Versao do manifest.json (cache-busting `?v=` do module_url). Manter igual: tests/test_const.py confere.
VERSION = "0.12.10"

# Opcoes
CONF_MAX_DAYS = "max_days"
DEFAULT_MAX_DAYS = 60
MAX_DAYS_CEILING = 120
# Teto proprio do Planner (periodo padrao = 365 dias): independe do `max_days` das opcoes.
PLANNER_MAX_DAYS = 366

# Piso da janela de datas do painel (antes disso a historia desta casa nao presta).
MIN_DATE = "2024-01-01"

# Series SINTETICAS de um no com filhos. Nao sao entidades do HA: o id e' o prefixo + o
# entity_id do pai, e o valor e' derivado dos filhos DIRETOS (nunca dos netos, senao o neto
# entraria duas vezes — uma na soma do pai dele, outra na do avo).
SUM_PREFIX = "sum:"              # soma dos filhos diretos
UNTRACKED_PREFIX = "untracked:"  # pai - soma dos filhos diretos

# Raiz da arvore = consumo da casa (o `Total consumed` do painel de Energia). NAO e' entidade:
# o HA o deriva das 5 fontes no frontend, e nos derivamos igual (ver series._home_grid). Os
# devices de topo sao os "filhos" dele, entao `untracked:home` = o `Untracked consumption` do HA.
HOME_ID = "home"
HOME_LABEL = "Total consumed"

# Tabelas do recorder. Sem prefixo de schema: a sessao do recorder ja vem no search_path certo.
TBL_STATES = "states"
TBL_STATES_META = "states_meta"
TBL_STATISTICS = "statistics"
TBL_STATISTICS_SHORT_TERM = "statistics_short_term"
TBL_STATISTICS_META = "statistics_meta"

# --- Planner -------------------------------------------------------------------------------
# Pasta das contas da EDP (AAAA-MM.pdf/.xml + indice contas.json).
BILLS_DIR = "/media/EDP"

# O sensor da previsao do Solcast mudou de significado: ate 2026-11-24 o `state` gravado no
# `statistics` era o P10; desde esta data e' o P50 (verificado contra a geracao real).
SOLCAST_STATE_IS_P50_FROM = "2026-11-25"
FORECAST_ENTITY = "sensor.solcast_pv_forecast_forecast_tomorrow"

# Circuitos de backup do inversor (hardcode da instancia; nao estao no painel de Energia).
BACKUP_ENTITIES = ("sensor.djt_pvac_110_energy", "sensor.djt_pvac_220_energy")

# Carga (SOC, %) do conjunto de baterias, para o SOC real do dia (hardcode da instancia).
BATTERY_SOC_ENTITY = "sensor.batteries_state_of_capacity"
