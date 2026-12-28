---
description: Prova de runtime da integração — carregou, abas Acompanhamento/Planner/Contas EDP/Analytics, comandos WS, 16 entidades de regra + 2 sensores, upload de conta, reload sem "Overwriting panel". Uso /ea-verify [quick|full]
---

Verificação de que a integração está **de fato** funcionando no HA. Arg `$ARGUMENTS`
(default = `quick`). **Nada aqui escreve no HA** exceto o reload da entry no passo 5 (`full`), que
precisa de confirmação do usuário.

Tudo passa pelo MCP `ha-mcp` ou pelo navegador — não há shell no servidor.

## 1. O que está instalado é o que está neste repo
```
ha_get_hacs_info(action="search", query="energy analytics", category="integration")
```
Compare `installed_version` com a última tag (`git describe --tags --abbrev=0`) e com a última release
(`gh release list --limit 1`): as três têm de ser iguais. Divergiu = falta baixar pelo HACS, ou falta empurrar daqui.
`pending_update: true` = o GitHub tem coisa que o HA não tem.

## 2. Carregou sem erro
```
ha_get_logs(source="error_log", search="energy_analytics", limit=30)
ha_get_logs(source="system", level="ERROR", search="energy_analytics")
```
Esperado: vazio.

## 3. A config entry existe e está habilitada
```
ha_get_integration(query="Energy Analytics", include_options=True)
```
`state` = `loaded`, `disabled_by` = `null`, `options.max_days` = o esperado (hoje `15`).

## 4. Painel + comandos WS (visual)

Use a **extensão do Chrome** (`claude-in-chrome`), não o Playwright: ela reaproveita a sessão do
usuário. O Playwright sobe perfil limpo e cai no `/auth/authorize` — e login com senha não é coisa
que se faça por automação.

- navegar para `http://homeassistant:8123/energy-analytics` — abre na última aba usada (na primeira vez, **Acompanhamento**); a
  aba **Analytics** carrega o `analytics.js`/ECharts só quando é aberta
- **Energy Analytics** na sidebar, com `mdi:chart-bell-curve-cumulative` (só admin vê). Ela é longa:
  **role até o fim** antes de dizer que não está lá
- **aba Analytics**: a árvore carrega com **33 linhas** e indentação = `energy_analytics/tree`
  respondeu; marcar `PWM Grid Energy` desenha o gráfico = `energy_analytics/series` respondeu
  (continua valendo o que passava nos passos 1–5 da v0.1.1)
- **aba Planner**: renderiza o selo, a tabela de regras, "Estatística" e "Estimado base anual"; **aba Acompanhamento**: tabela do dia e troca de data
  (= `planner_rules` + `planner_data` responderam); sem aviso vermelho de carga
- console sem erro **do painel**; screenshot para o registro

⚠️ **A primeira screenshot costuma sair preta** — é a página ainda montando, não falha do painel.
Confirme pelo DOM antes de concluir qualquer coisa.

⚠️ **`document.querySelector` NÃO atravessa shadow DOM.** O painel vive aninhado dentro de
`home-assistant` → `home-assistant-main` → `partial-panel-resolver`, então a busca rasa devolve
`null` e parece que o elemento não montou. Use travessia recursiva:

```js
function deepFind(sel, root=document, seen=new Set()){ if(seen.has(root))return null; seen.add(root);
  const h=root.querySelector&&root.querySelector(sel); if(h)return h;
  for(const n of (root.querySelectorAll?root.querySelectorAll("*"):[])) if(n.shadowRoot){
    const r=deepFind(sel,n.shadowRoot,seen); if(r)return r;} return null;}
const el = deepFind("energy-analytics-panel");   // invólucro: el._views.planner / el._views.analytics
// dentro do Analytics: el._views.analytics.shadowRoot.getElementById('from')
```

O registro do painel também sai direto do hass:
`document.querySelector("home-assistant").hass.panels["energy-analytics"]`.

**Regressão a testar sempre** (invariante 8b): esvaziar o campo `Até` e clicar ▶ **não** pode
lançar nada nem deslocar `De`. Já foi `RangeError: Invalid time value`, corrigido na v0.1.1.

## 4b. Planner — backend (sem browser)

```
ha_call_service(ws_command="energy_analytics/planner_rules")       # valores + tabela (16 linhas)
ha_call_service(ws_command="energy_analytics/planner_data",
                data={"from": "<ontem-30>", "to": "<ontem>"})       # d0, n, h (24·n), fc, util, cost, gaps…
ha_call_service(ws_command="energy_analytics/bills")                # {contas, falhas, erro}
```
- **16 entidades**: `ha_search`/`ha_get_state` em `number.planner_*` (15) e
  `switch.planner_correcao_geracao_real` (1), todas com `entity_category: config`, device
  "Energy Analytics Planner".
- **2 sensores**: `sensor.planner_piso_soc` (%) e `sensor.planner_fase_descarga` (`dia` | `noite` |
  `sem_dados`), disponíveis.
- **`planner_apply`** inválido recusa: `{"valores": {"soc_minimo": 95}}` → erro `invalid_rules` com
  `error.erros` (lista). Um apply **válido** muda estado de produção — só com confirmação do usuário
  (ex.: reaplicar os valores atuais devolvidos por `planner_rules`).
- **`bills_scan`** (admin): `{lidas_agora, falhas, total}`; confira depois `/media/EDP/contas.json`
  pelo `ha-ssh`.
- **Upload**: `POST /api/energy_analytics/bills` com token de **admin** e um arquivo **sintético**
  (nunca conta real) devolve `{acao, referencia, mensagem}`; sem admin → 403; mesma referência com
  conteúdo diferente → `recusar` (409). Pelo navegador: botão "Enviar conta". Depois do teste,
  apague o arquivo sintético da pasta (pelo `ha-ssh`, com aprovação) **e rode `bills_scan` de novo**
  para a entrada dele sair do `contas.json`.
- **Serviço**: `ha_call_service(domain="energy_analytics", service="ler_contas")` → notificação
  persistente "Energy Analytics: contas da EDP".
- **Hassfest/logs**: procurar aviso do serviço registrado em `async_setup_entry` (ver `decisions.md`).

## 5. `full` — ciclo de reload
Recarregar a entry **2×** (Configurações → Dispositivos e serviços → ⋮ → Recarregar) e conferir
que o log **não** traz `ValueError: Overwriting panel` (invariante H3) nem
`RuntimeError: Cannot register... already registered` nos estáticos.

## Relate

Uma linha por item: passou / falhou / **não verificado**. Não diga que funciona sem ter visto.

Estado conhecido (2026-12-28, `v0.12.8`): **passos 1–3 OK** (versão instalada, log limpo, entry `loaded`) e
18 entidades disponíveis. O passo 4 (telas), o resto do 4b e o 5 **não** foram refeitos nessa data.
Histórico da v0.1.1: HACS `installed_version: v0.1.1`,
entry `loaded`, log limpo, painel na sidebar, gráfico traçado (192 pontos num dia parcial, 288 num
dia completo), console sem erro do painel, reload 2× sem `Overwriting panel`.

Erro de console que **não é deste projeto** e vai aparecer: o card-mod (`/www/community/
lovelace-card-mod/card-mod.js`) falha ao carregar e leva junto um `InvalidStateError` de transição.
Não confunda com falha do painel.

## Exercitar os comandos WS sem browser

O `ha_call_service` tem escape hatch de WebSocket cru — resolve o passo 4 menos a parte visual:
```
ha_call_service(ws_command="energy_analytics/tree")
ha_call_service(ws_command="energy_analytics/series",
                data={"entities": ["sensor.pwm_grid_energy"], "from": "...", "to": "...",
                      "source": "statistics", "degree": "auto"})
```
E o passo 5 sai por `homeassistant.reload_config_entry` com `entry_id`, 2×, conferindo o log depois.
