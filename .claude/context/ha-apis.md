# APIs do Home Assistant usadas — conferidas contra o fonte do HA **2026.7.4**

Tudo abaixo foi verificado contra o código do HA **2026.7.4**, não de memória.

Para reconferir: fonte público do `home-assistant/core` na tag da versão alvo, ou comportamento
observado pelo MCP `ha-mcp` — não há acesso ao fonte dentro do servidor. Se a versão do HA subir e
algo aqui divergir, marque como não verificado em vez de assumir.

## Recorder

```python
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.util import session_scope
```

- **`session_scope` mora em `homeassistant/helpers/recorder.py`** e é apenas **re-exportado** por
  `components/recorder/util.py` (linhas ~30-34, com `# noqa: F401`). Procurar a definição em
  `util.py` não acha nada — o import continua válido.
- **`read_only=True` NÃO impede escrita.** Docstring do próprio HA: "does not prevent the session
  from writing and is not a security measure". Ele só dispensa o commit.
- `get_instance(hass).async_add_executor_job(fn)` roda no `_db_executor` do recorder — é o
  executor certo para SQL. **Não** é onde a CPU (regressão) deve rodar.

## SQL via SQLAlchemy `text()`

```python
from sqlalchemy import bindparam, text
stmt = text(sql).bindparams(bindparam("ids", expanding=True))
session.execute(stmt, {"ids": [1, 2, 3]})
```

`expanding=True` é obrigatório para `... IN :ids`. `= ANY(:ids)` (estilo psycopg) **não**
sobrevive ao `text()` sem tipagem.

## Prefs do painel de Energia

```python
from homeassistant.components.energy.data import async_get_manager
manager = await async_get_manager(hass)
manager.data          # espelha .storage/energy
```

`async_get_manager` é `@singleton.singleton(f"{DOMAIN}_manager")` — barato de chamar, não relê
disco a cada vez.

⚠️ **Schema do `grid`:** nesta instância a fonte `grid` guarda `stat_energy_from` /
`stat_energy_to` **planos**, não dentro de listas `flow_from` / `flow_to`. O código lê o plano
primeiro e só cai para a lista como fallback (`energy_tree._flat`). Assumir só a forma de lista
sobrescreve os valores reais com `None`.

## Arquivos estáticos (HA 2024.7+)

```python
from homeassistant.components.http import StaticPathConfig
await hass.http.async_register_static_paths([
    StaticPathConfig(url_path, str(path), cache_headers)   # cache_headers=False aqui
])
```

Idempotente **não** é: o router do aiohttp recusa o mesmo prefixo duas vezes. Guardar por flag.

## Painel

```python
from homeassistant.components import frontend, panel_custom
await panel_custom.async_register_panel(
    hass, frontend_url_path=..., webcomponent_name=..., module_url=...,
    sidebar_title=..., sidebar_icon=..., require_admin=True, embed_iframe=False)
frontend.async_remove_panel(hass, PANEL_URL)      # no unload, sempre
```

`module_url` é carregado como **ES module** — por isso o ECharts vendorizado precisa ser o build
**ESM** (`echarts.esm.min.js`), não o UMD.

## WebSocket

```python
from homeassistant.components import websocket_api

@websocket_api.websocket_command({vol.Required("type"): "energy_analytics/series", ...})
@websocket_api.async_response
async def ws_series(hass, connection, msg): ...

websocket_api.async_register_command(hass, ws_series)
```

Escolhido em vez de `HomeAssistantView` porque o painel **já tem sessão autenticada**: sem Bearer
token, sem CORS, sem token expirando no meio da sessão. No front: `hass.callWS({type: ..., ...})`.

## `Store` (regras do Planner)

```python
from homeassistant.helpers.storage import Store
store = Store(hass, STORE_VERSION, "energy_analytics.planner")   # .storage/energy_analytics.planner
data = await store.async_load(); await store.async_save({...})
```

Conteúdo: `{"valores": {...16 chaves...}, "aplicado_em": ISO|null}`. **Uma única instância**
(`rules.async_get_rules`), registrada em `hass.data[DOMAIN]["planner_rules"]` **antes de qualquer
`await`** e carregada uma vez (`asyncio.Lock`): `number` e `switch` montam em paralelo e, sem isso,
cada um criaria o seu. `async_setup_entry` chama `async_get_rules` **antes** de
`async_forward_entry_setups`. O store sobrevive ao reload da entry (está em memória e é gravado a
cada aplicação). Valor salvo inválido cai nos padrões.

## Plataformas `number` e `switch`

```python
PLATFORMS = ["number", "switch"]
await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)      # setup
await hass.config_entries.async_unload_platforms(entry, PLATFORMS)          # unload (retornar o resultado)
```

Entidades com `_attr_has_entity_name` **não** usado: o `entity_id` sai do `name`
(`"Planner SOC meta"` → `number.planner_soc_meta`), então o slug do nome tem de ser exatamente
`planner_<key>` (teste em `test_rules`). `unique_id = planner_<key>`, `should_poll=False`,
`EntityCategory.CONFIG`, `DeviceInfo(identifiers={(DOMAIN, "planner")})`. `NumberMode.BOX`, passo e
unidade vêm de `RuleSpec`. Nomes pt-BR fixos em `rules.ROTULOS` (sem traduções de entidade).
`async_set_native_value`/`async_turn_on|off` chamam `rules.async_aplicar`; `RulesError` é `ValueError`,
que o HA mostra ao usuário como erro do serviço.

## Dispatcher

```python
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
async_dispatcher_send(hass, SIGNAL_UPDATED)                    # rules.async_aplicar, depois do save
self.async_on_remove(async_dispatcher_connect(hass, SIGNAL_UPDATED, self.async_write_ha_state))
```

`SIGNAL_UPDATED = "energy_analytics_planner_updated"`. Qualquer escrita (WS, number, switch) acorda as
16 entidades.

## `HomeAssistantView` (upload das contas)

```python
class BillsUploadView(HomeAssistantView):
    url = "/api/energy_analytics/bills"; name = "api:energy_analytics:bills"; requires_auth = True
    def __init__(self, hass): self._hass = hass          # hass vem no CONSTRUTOR
    async def post(self, request): ...                   # request.get("hass_user").is_admin; request.multipart()
hass.http.register_view(BillsUploadView(hass))           # uma vez por processo (flag)
```

⚠️ **Não usar `request.app["hass"]`**: nesta versão a chave é uma `AppKey`, e o acesso por string
falha. A view recebe `hass` no construtor e guarda em `self._hass`. A classe é definida sob demanda
(`_view_cls`, `lru_cache`) para o módulo importar sem o HA nos testes. Admin: checar
`request["hass_user"].is_admin` (a view não tem `require_admin`). O corpo é lido em *streaming*
(`campo.read_chunk`) com limite de 10 MB no fluxo; `content_length` só serve de pré-checagem (com folga
de 64 KB de overhead multipart). Arquivo vai para temporário na própria pasta das contas (mesmo FS, para
o `os.link`) e todo I/O de arquivo passa pelo executor geral.

No front o POST é `fetch` com `Authorization: Bearer <access_token>` (a view é HTTP, não WS).

## Serviço

`services.yaml` com `ler_contas: {}` + `services` nos `translations`. Registrado em
`async_setup_entry` por `hass.services.async_register(DOMAIN, "ler_contas", handler)` (uma vez por
processo). **Hassfest pode avisar** que o serviço deveria estar em `async_setup` — verificar no deploy.
Resultado vai por `persistent_notification.async_create(..., notification_id="energy_analytics_contas")`.

## Contrato dos dois comandos do Analytics

- `energy_analytics/tree` →
  `{nodes: [{entity,label,color,depth,group,children}], sources[], max_days, min_date, today}`.
  Nó com filhos gera duas linhas extras com `{parent, synthetic: "sum"|"untracked"}`, cujo `entity`
  **não é `entity_id`**: `sum:<pai>` e `untracked:<pai>`. A raiz dos devices é `home`
  (`Total consumed`), também **não é `entity_id`** — é derivada das 5 fontes, e seus filhos são os
  devices de topo.
- `energy_analytics/series` — params `{entities[], from, to, source, degree}` →
  ```
  {step_min, sample_min, days[], unit, degree,
   series: [{entity, day, points[[min,val]], curve[[min,val]], dropped[], segments[], total}],
   means:  [{entity, points, curve, segments, days}],
   missing[], dropped_total}
  ```
  cada `segment` = `{x0, x1, direction: up|down|flat, n, degree, coef[], r2, equation, t}`.

## Contrato dos comandos do Planner

Resumo; o detalhe de cada campo está no `README.md` (seção *API (WebSocket)*).

- `planner_rules` → `{valores, aplicado_em, tabela[{key,kind,default,min,max,step,unit}]}`.
- `planner_apply {valores}` *(admin)* → `{aplicado_em, valores}`.
- `planner_data {from,to}` → `{d0,n,h,fc,util,cost,fixed,bills_used,borrowed_days,gaps,aviso_contas}`.
- `bills` → `{contas, falhas, erro}`; `bills_scan` *(admin)* → `{lidas_agora, falhas, total}`;
  `bill_confirm {referencia}` *(admin)* → `{referencia, confirmada}`.
- Erros (`code`): `invalid_date`, `invalid_request`, `energy_not_configured`, `bills_unavailable`,
  `not_found`, `invalid_rules`.

**Forma do erro `invalid_rules`:** `connection.send_error` não aceita campos extras, então
`ws_planner_apply` monta a resposta à mão com `connection.send_message({"id", "type": "result",
"success": False, "error": {"code": "invalid_rules", "message": "<erros juntos por '; '>",
"erros": [..]}})`. No front, `callWS` rejeita com esse objeto: a lista está em `err.error.erros`
(e `err.message`/`err.error.message` traz a versão em uma linha).
