# Arquitetura — `custom_components/energy_analytics`

Integração HA (`integration_type: service`). O **Analytics** não cria entidade nenhuma; o **Planner**
cria 16 (`number`/`switch`). O `async_setup_entry` registra:

1. **arquivos estáticos** em `/energy_analytics_static` (`www/`) — uma vez por processo,
   guardado por `hass.data[DOMAIN]["static_registered"]`, porque o router do aiohttp recusa o
   mesmo prefixo duas vezes;
2. **comandos WebSocket**: `tree`, `series` (Analytics) e `planner_data`, `planner_rules`,
   `planner_apply`, `bills`, `bills_scan`, `bill_confirm` (Planner);
3. **a view de upload** `POST /api/energy_analytics/bills` e o **serviço** `ler_contas` — cada um
   uma vez por processo (flags `bills_view_registered` / `bills_service_registered`);
4. **um painel na sidebar** via `panel_custom.async_register_panel(..., embed_iframe=False,
   require_admin=True)`, `module_url = /energy_analytics_static/panel.js?v=<const.VERSION>`;
5. **o `Store` das regras** (`rules.async_get_rules`, **antes** das plataformas) e as plataformas
   `number` e `switch` (`PLATFORMS`). O unload remove o painel e descarrega as plataformas.

## Fluxo de uma consulta (Analytics)

```
analytics.js  hass.callWS({type:"energy_analytics/series", entities, from, to, source, degree})
   │
   ▼
websocket.ws_series          valida vol.Schema, aplica o teto max_days
   │
   ▼
energy_tree.async_get_tree   prefs AO VIVO (energy.data.async_get_manager) — sem arquivo
   │
   ▼
series.fetch                 async: monta janela, resolve metadata_id, puxa linhas
   │     ├── recorder_db.query(...)      ── executor DO RECORDER ── SELECT
   │     └── hass.async_add_executor_job(_assemble, ...) ── executor GERAL ── CPU
   │             └── fit.fit(points, degree, sample, step_min)   (uma vez por série e por média)
   ▼
{step_min, sample_min, days[], unit, degree, series[], means[], missing[], dropped_total}
```

**A separação de executores é regra, não estilo.** SQL no executor do recorder; a regressão
(centenas a milhares de ajustes por consulta) no executor geral. Rodar o `fit` dentro do executor
do recorder segura a gravação de estados e o HA começa a acumular eventos.

## Fluxo do Planner

```
planner.js  callWS planner_rules ─► rules.async_get_rules (Store único)   valores + tabela (faixas/passos)
            callWS planner_data {from,to}
              → websocket.ws_planner_data     teto PLANNER_MAX_DAYS (366), datas invertidas são trocadas
              → planner_data.fetch
                   ├─ executor GERAL:   ler_contas(BILLS_DIR)               contas.json
                   ├─ recorder_db.query ×4  (horas, diário, previsão state, previsão attrs)  só SELECT
                   └─ executor GERAL:   _build → previsoes, dia_util, custo_por_dia
            planner_sim.simulate(D, R)    NO NAVEGADOR; R.socMax/socMin em FRAÇÃO (0.95)
            callWS planner_apply {valores}  (admin)
              → rules.async_aplicar → valida → Store.async_save → dispatcher SIGNAL_UPDATED
              → as 16 entidades fazem async_write_ha_state
```

As entidades number/switch chamam o **mesmo** `async_aplicar` (um `number.set_value` e o "Aplicar"
do painel são equivalentes). O Store é **fonte única** dos valores; a entidade só o espelha.

Contas:

```
envio   POST /api/energy_analytics/bills (multipart "file") → temp BILLS_DIR/.upload-<uuid>
          → bills_api.processar_upload (executor geral, sob asyncio.Lock): lê a referência do
            CONTEÚDO, decide gravar/ignorar/recusar, grava AAAA-MM.ext sem sobrescrever
leitura serviço ler_contas | WS bills_scan → bills_api.async_ler_contas → edp_reader.gravar
          (executor geral; .tmp + os.replace; reaproveita conta com mesmo SHA-256) → notificação persistente
tela    WS bills → planner_data.ler_contas → resumo sem instalacao/nota_fiscal
```

## Módulos

| Arquivo | Papel |
|---|---|
| `__init__.py` | setup/unload da entry: estáticos + WS + view + serviço + painel + Store + plataformas |
| `config_flow.py` | instância única (`async_set_unique_id(DOMAIN)`); OptionsFlow com `max_days` |
| `const.py` | `DOMAIN`, URLs do painel, `VERSION` (= manifest; `tests/test_const.py` confere), `MIN_DATE`, nomes de tabela, `DEFAULT_MAX_DAYS=60`, `MAX_DAYS_CEILING=120`, `PLANNER_MAX_DAYS=366`, `BILLS_DIR`, `SOLCAST_STATE_IS_P50_FROM`, `FORECAST_ENTITY`, `BACKUP_ENTITIES` |
| `recorder_db.py` | `async query(hass, sql, params, expanding)` — **só SELECT** |
| `energy_tree.py` | `EnergyTree` + `async_get_tree(hass)` — prefs ao vivo |
| `series.py` | SQL por fonte, bucketização de 24 h, contexto, média entre dias |
| `fit.py` | segmentação + OLS por trecho + AICc + descarte por resíduo. Puro `math`/`statistics`; **não editar** (paridade) |
| `tree.py` | árvore plana (`entity,label,color,depth,group,children`) |
| `labels.py` | `pretty()` = `getStatisticLabel` do HA (nome vem do `hass.states`) |
| `palette.py` | cores do HA — **não editar** (regra de cor + paridade) |
| `websocket.py` | os comandos WS (Analytics e Planner) |
| `rules.py` | tabela das 16 regras (`RULES`), `validar`, `RulesStore` (Store `energy_analytics.planner`), `async_get_rules`, `async_aplicar`. Parte pura sem import do HA |
| `entity_base.py` `number.py` `switch.py` | `RuleEntity` (device "Energy Analytics Planner", `EntityCategory.CONFIG`, `unique_id=planner_<key>`) e as plataformas |
| `planner_data.py` | horas, previsão, custo por dia; funções puras no topo, SQL e `fetch` embaixo |
| `holidays.py` | `dia_util` (feriados fixos + móveis; Carnaval só a terça, como o protótipo) |
| `edp_reader.py` | `ler_xml`, `ler_pdf` (pypdf), `ler_conta`, `montar`, `gravar` — I/O bloqueante, só no executor geral |
| `bills_api.py` | `decidir_destino`/`processar_upload`/`confirmar` (puras/arquivo), view, serviço, notificação |
| `services.yaml` + `translations/` | serviço `ler_contas` (sem campos) |
| `www/panel.js` | **invólucro**: barra de abas Acompanhamento/Planner/Analytics (as duas primeiras são o mesmo elemento, `page`); monta cada tela uma vez e só as esconde; `analytics.js` (e o ECharts) por `import()` na 1ª abertura; repassa o `?v=` do módulo aos irmãos |
| `www/analytics.js` | o painel original (`energy-analytics-view`), lógica inalterada — invariantes 7b–11 e H1 |
| `www/planner_day.js` | Acompanhamento: resumo por faixa (dia/mês/ano), curvas de SOC, formato da célula |
| `www/planner.js` | abas Acompanhamento e Planner (`energy-planner-view`): textos, tabelas, regras, contas, upload (`fetch` + Bearer) |
| `www/planner_sim.js` | `simulate(D, R)`: porte do `sim.js`; `{invalid, motivo}` se SOC mín ≥ meta; `cost` nulo → sem R$ |
| `www/echarts.esm.min.js` | ECharts **5.6.1** ESM, ~1 MB, **vendorizado** — sem CDN, funciona offline; só o Analytics usa |
| `tests/` | `test_*.py` (unittest; módulos puros carregados sem HA) e `js/sim.test.mjs` (`node --test`) |

## Fontes de dado (`series.SOURCES`)

| chave | tabela | bucket | delta vem de |
|---|---|---|---|
| `states` | `states` + `states_meta` | 5 min (último `state` do bucket) | `state`, **com clamp em 0** (reset de contador) |
| `short_term` | `statistics_short_term` | 5 min | `sum`, **sem clamp** (export/carga são negativos legítimos) |
| `statistics` | `statistics` | 1 h | `sum`, **sem clamp** |

Constantes de contexto: `EXT_HOURS = 3`, `EXT_SEARCH_SEC = 12*3600`, `_LOOKBACK = 86400`.

## SQL — forma obrigatória

- bind nomeado `:x` (SQLAlchemy `text()`);
- lista de ids: `metadata_id IN :ids` com `bindparam(name, expanding=True)` — `text()` + psycopg2
  **não** passa lista para `ANY` sem tipagem explícita;
- `CAST(... AS double precision)` / `CAST(... AS bigint)`, não `::`;
- **sem prefixo `public.`** — a sessão do recorder já vem no `search_path` certo;
- fuso vem de `hass.config.time_zone`, nunca de variável de ambiente.

`DISTINCT ON` e o operador de regex `~` são **Postgres-only** e isso é aceito (escopo pessoal,
recorder é TimescaleDB/Postgres).

Mudou SQL, bind ou bucketização? A prova é a skill **`ea-parity-check`**.

## Planner — fontes de dado (`planner_data`)

Horário, de `statistics` (1 h), deltas de `sum` com delta negativo → 0. As 5 primeiras entidades vêm
das prefs ao vivo do painel de Energia; as 2 de backup (`const.BACKUP_ENTITIES`) são hardcode da
instância e somam na coluna 5 de `h`. Previsão do dia D = snapshot da noite de D-1: atributos
`estimate10`/`estimate` do `FORECAST_ENTITY` em `states`, senão o `state` do `statistics` (P10 até
2026-11-24, P50 desde 2026-11-25), com o valor que falta estimado pela razão P50/P10 por faixa de
"P10 / céu limpo do mês" (contexto de 120 dias antes de `from`). Custo: preço do kWh e do crédito,
bandeira e calibração `fg`/`fx` (kWh da conta ÷ kWh do HA) do `contas.json`; dias fora das contas
usam o preço da conta mais próxima, `fg = fx = 1`, e entram em `borrowed_days`.

## Pendências conhecidas

Lista curta de menores adiados (varredura de `.upload-*`, a11y do
diálogo, etc.): ver *Pendências conhecidas* em `decisions.md`.
