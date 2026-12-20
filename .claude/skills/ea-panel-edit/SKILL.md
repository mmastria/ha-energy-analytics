---
name: ea-panel-edit
description: Editar a UI do painel — www/analytics.js (gráfico, ECharts), www/planner.js e planner_sim.js (aba Planner) e o invólucro www/panel.js (abas). Use para qualquer mudança visual, de controle ou de eixo. Codifica as invariantes 7b/8/8b/9 e H1 (analytics.js) e as do Planner, que regridem em silêncio.
---

# Editar a UI do painel (`www/*.js`)

Desde 2026-12-17 a UI são **quatro arquivos** (`panel.js` já não é "a UI inteira"):

| arquivo | o que é | regras |
|---|---|---|
| `panel.js` | invólucro `energy-analytics-panel` (o que a sidebar registra): barra de abas, monta cada tela uma vez e só as esconde, importa `analytics.js` só na 1ª abertura | **H1** (`set hass` só guarda e repassa); repassar `hass`/`narrow` antes de inserir no DOM; o `?v=` do módulo vai para os irmãos |
| `analytics.js` | o **painel original** (`energy-analytics-view`), movido sem mudança de lógica | tudo abaixo (7b–11, H1). **Não editar à toa**: é cópia fiel do painel antigo e a paridade do Analytics depende dele |
| `planner.js` | aba Planner (`energy-planner-view`) | H1; faixas/padrões/passos vêm de `planner_rules` (nunca duplicar no JS); valor fora da faixa **não** é clampado na tela; passo de data recarrega com debounce e não desenha antes da resposta (8b); `esc()` em todo texto injetado em `innerHTML` |
| `planner_sim.js` | `simulate(D, R)`, porte do `sim.js` do protótipo | **paridade numérica**: não "otimizar" a lógica; `R.socMax`/`R.socMin` são **FRAÇÕES** (0.95), internamente em %; ver `invariants.md` (P1–P7) |

As armadilhas abaixo não dão erro — elas mudam o desenho e ninguém percebe. **Leia
`.claude/context/invariants.md` antes de tocar.**

## As cinco que já quebraram (`analytics.js`)

1. **`set hass(hass)` só guarda** (`this._hass = hass`). Ele dispara a cada mudança de estado do HA
   — dezenas por segundo. `build()` ou `callWS` ali derruba o painel. (**H1**)
2. **`min`/`max` do eixo Y vão SEMPRE explícitos.** `setOption` faz **merge**: omitir deixa o limite
   anterior sobreviver à troca. (**8**)
3. **`ensureY` só recalcula quando muda `state.yKey` = `datas|modo|Pontos|entidades`.**
   `Curva`/`Média`, fonte e grau **não** mexem na régua — comparar dois desenhos exige a mesma
   régua. Dois regimes: com `Pontos`, régua sai dos pontos **mantidos** + média; sem `Pontos`, sai
   das **curvas** (visíveis ou não) com folga `_SLACK`. (**8**)
4. **`datesChanged` NÃO chama `build()`.** Recarrega com debounce de 250 ms; `build()` antes da
   resposta calcula a régua com o payload velho sob a chave nova e ela congela errada. Campo de
   data vazio = digitação em andamento, não completar com hoje. (**8b**)
5. **O `onchange` do checkbox não re-renderiza a árvore** — o `<label>` re-dispara o toggle sobre o
   input novo e desmarca de volta. Atualize só a classe da linha. (**9**)

E: **a linha de média desenha SEMPRE `m.curve`**, nunca `m.points` (**7b**). Os três botões
(`Pontos`/`Curva`/`Média`) são **só aparência** — nenhum deles altera número nenhum.

## Coisas do HA que o painel precisa respeitar

- **ES module**: `module_url` é carregado como módulo. O ECharts vendorizado tem que ser o build
  **ESM**. Não trocar por UMD, não voltar para CDN (offline/CSP mataria o painel).
- **`ResizeObserver`** no host dispara `chart.resize()` — a sidebar colapsando e o `narrow` mudam a
  largura sem `window.resize`.
- **Shadow DOM** isola o CSS escuro do painel do tema do HA. Estilo novo entra dentro do shadow.
- Dados só por `this._hass.callWS(...)`. Sem `fetch`, sem token, sem CORS. **Única exceção:** o
  envio de conta do `planner.js` (`POST /api/energy_analytics/bills` com `Authorization: Bearer`).
- Pontos de contexto: o front **descarta `x<0` e `x>1440`** — eles existem só para o cálculo.

## Depois de editar

```bash
for f in custom_components/energy_analytics/www/{panel,analytics,planner,planner_sim,planner_day}.js; do node --check "$f"; done
node --test        # mexeu em planner_sim.js? (não use `node --test tests/js/`: falha no Node 22)
```
Depois `/ea-deploy` (o navegador cacheia: recarregue com cache desligado, ou confirme que o arquivo
servido em `/energy_analytics_static/<arquivo>.js` é o novo; o `?v=` vem de `const.VERSION`, então
mudança de JS que precisa furar o cache pede bump de versão — manifest **e** `const.py`).

Prova visual em `http://homeassistant:8123/energy-analytics` — ver `/ea-verify`. As duas telas ficam
no shadow root do `energy-analytics-panel` (`_views.planner` / `_views.analytics`), cada uma com o
seu. Marcar entidade no Analytics: clicar em `.row[title="<entity_id>"] input` dentro do shadow root
da `energy-analytics-view`.
