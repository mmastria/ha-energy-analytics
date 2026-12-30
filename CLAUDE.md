# CLAUDE.md — Energy Analytics

Guia para o Claude Code neste repositório. **Projeto autônomo** — não depende do repo de config do
Home Assistant (`~/wrk/homeassistant`).

## O que é

Integração custom do Home Assistant que registra um **painel na sidebar** sobrepondo **perfis
diários de 24 h** das entidades do painel de Energia (5 fontes + 28 devices), lendo `states` e
`statistics*` pela **sessão do recorder** — **somente `SELECT`**.

Serve para comparar o **formato** do dia (quando a casa consome), não o total do mês. Totais por
dia/mês/ano são do painel de Energia oficial do HA.

O painel tem **quatro abas**: **Acompanhamento** (1ª, padrão: dia/mês/ano real x estimado: gráfico de SOC, tabela e card Agora), **Planner**, **Contas EDP**
e **Analytics** (o painel original). As três primeiras são o mesmo elemento (`planner.js`). O Planner
simula **no navegador** as regras de carga/descarga da bateria sobre os dados horários reais, expõe
as regras como **16 entidades** `number`/`switch` e lê as **contas da EDP** de `/media/EDP`
(XML NF3e ou PDF) para dar preço ao kWh. Decisões e exceções de 2026-12-17: `decisions.md`.

A curva desenhada é **regressão polinomial por trecho** (OLS, grau por AICc), não interpolação.

## ⚠️ Regras duras

1. **SOMENTE LEITURA sobre o banco de produção.** Nenhum `INSERT`/`UPDATE`/`DELETE`, nunca.
   `session_scope(read_only=True)` **não** é barreira — a garantia é o código só emitir SELECT.
   *Exceção aprovada em 2026-12-17:* a integração agora também escreve **fora do banco** — o
   `Store` das regras do Planner, as entidades `number`/`switch` e, em `/media/EDP`, as contas
   enviadas (`AAAA-MM.pdf|xml`, sem sobrescrever) e o índice `contas.json`. O recorder continua só `SELECT`.
2. **Antes de mexer em `fit.py`, `series.py`, `www/analytics.js`, `www/planner_sim.js` ou `www/planner.js`, leia
   `.claude/context/invariants.md`.** Cada invariante é um bug real já pago. Um `setOption` sem
   `min`/`max` explícito ou um `build()` dentro do `datesChanged` regride o painel sem erro nenhum.
   (As de UI 7b–11 valem para o `analytics.js`; o `panel.js` agora é só o invólucro das abas.)
3. **`fit.py` e `palette.py` são idênticos, byte a byte, à implementação de referência** usada em
   `ea-parity-check`. Editar qualquer um dos dois quebra a paridade e a regra de cor do HA.
4. **Executores separados:** SQL no executor do **recorder**, regressão no executor **geral**.
   Juntar os dois segura a gravação de estados do HA. Vale também para o Planner: o SQL de
   `planner_data` vai no do recorder; leitura/parse das contas e a montagem do payload, no geral.
5. **Nada de I/O bloqueante no event loop** — sem `open()`/`json.load()`/`connect()` em import ou
   em `async_setup_entry`. HA 2026.x levanta erro, não warning. Vale para o arquivo das contas
   (`edp_reader`, upload, `contas.json`): sempre `hass.async_add_executor_job`.
6. **A entrega é HACS, e HACS baixa do GitHub — não do seu disco.** Mudança só chega no HA depois
   de `git push` para `github.com/mmastria/ha-energy-analytics`. Commit não empurrado é mudança que
   não existe para o HA. Ver `.claude/context/ha-host.md` e a skill `ea-deploy`.
7. **O acesso ao servidor é por MCP e a entrega continua só pelo HACS.** `ha-mcp` e o navegador
   para o HA; `ha-ssh` para o host (leitura e comandos com aprovação, p.ex. `/media/EDP`). Não há
   shell livre nem cópia de arquivo para o servidor: **código só chega por `git push` + HACS**.
8. **Git aqui é normal** (o bloqueio de git é hook do outro repo, não deste).
9. **SQL é Postgres-only** (`DISTINCT ON`, operador de regex `~`). O recorder de produção é
   TimescaleDB/Postgres e isso é decisão aceita — não "portar para SQLite".
9a. **Repo público, dados reais fora.** Nenhum PDF/XML/`contas.json` real, CPF, nome, endereço ou IP
   em commit; fixtures de teste são sintéticas. `contas.json` nunca guarda dado pessoal.
9b. **Não distribuir.** Nada de PR em `home-assistant/brands` nem em `hacs/default`. O repo é
   público só porque o HACS exige para baixar; o ícone cinza "icon not available" no HACS é
   **esperado** e não é bug a corrigir. Ver *Não-distribuição* em `.claude/context/decisions.md`.
10. **Python local = `uv`, na versão do HA. SEMPRE.** Nada de `python3` do sistema: todo código
    Python que rodar aqui — validação, exercício do `fit.py`, script solto — vai por
    **`uv run`**. O interpretador do `.venv` tem que ser o **mesmo que o HA executa**
    (`python_version` do system health; o HA está em 3.14.10 e o uv só baixa até 3.14.7 no macOS, então o `.venv` fica em **3.14.6**: mesma série, patch diferente aceito, ver `decisions.md`), porque é ele que roda a integração —
    validar noutro é validar contra alvo que não existe. Antes de mexer, confira com **`/ea-env`**;
    quando o HA mudar de versão, o `/ea-env` apaga o `.venv` e o recria na versão nova.

## Comandos

Não há build nem lint. A verificação é **checagem estática + testes unitários das partes puras
(contas, regras, `planner_data`, simulação) + paridade contra o oráculo (Analytics) + prova de
runtime**. O que depende do HA (view, entidades, WS) só se prova no `/ea-verify`.

```bash
# checagem estática — a única porta antes do push
uv run python -m py_compile custom_components/energy_analytics/*.py
uv run python -m json.tool custom_components/energy_analytics/manifest.json >/dev/null
uv run python -m json.tool hacs.json >/dev/null
for f in custom_components/energy_analytics/www/{panel,analytics,planner,planner_sim,planner_day}.js; do node --check "$f"; done

# testes unitários (partes puras: contas, regras, planner_data, simulação)
uv run python -m unittest discover -s tests -v
node --test        # NÃO `node --test tests/js/`: no Node 22 o argumento diretório falha (ou use tests/js/*.test.mjs)
```

CI (`.github/workflows/validate.yml`): só `hacs/action` + `hassfest`. Nenhum roda Python daqui.

| slash | faz |
|---|---|
| `/ea-env` | confere o Python do `.venv` contra o do HA; recria se divergir |
| `/ea-deploy` | push + `ha_manage_hacs(download)` + restart (com confirmação) |
| `/ea-verify [quick\|full]` | prova de runtime: carregou, abas Acompanhamento/Planner/Contas EDP/Analytics, WS (`tree`/`series`/`planner_*`/`bills*`), 16 entidades, upload |
| `/ea-logs [n]` | logs do HA filtrados pela integração (`ha_get_logs`) |
| `/ea-parity [entidade] [de] [ate]` | compara o WS `series` com o Flask (porta 8766) |
| `/ea-release` | bump do `version` em `manifest.json`, `const.VERSION` **e** `pyproject.toml` + commit + tag + push + **release no GitHub** |

## Fluxo de uma consulta

```
analytics.js  hass.callWS("energy_analytics/series", {entities, from, to, source, degree})
  → websocket.ws_series      valida vol.Schema, aplica teto max_days
  → energy_tree.async_get_tree   prefs AO VIVO do manager de Energia (sem arquivo)
  → series.fetch
       ├─ recorder_db.query(...)               executor DO RECORDER — só SELECT
       └─ hass.async_add_executor_job(_assemble)  executor GERAL — fit.fit() por série e por média
```

Planner (aba 2): `planner.js` chama `planner_rules` + `planner_data {from,to}`
(`websocket.ws_planner_data` → `planner_data.fetch`: SQL no executor do recorder, contas e montagem
no geral) e **simula no navegador** (`planner_sim.js`). "Aplicar às regras" → `planner_apply` →
`rules.async_aplicar` (único caminho de escrita; o `number`/`switch` também passa por ele) →
`Store` + dispatcher → as 16 entidades atualizam. Contas: upload `POST /api/energy_analytics/bills`
→ `bills_api.processar_upload`; leitura por serviço `ler_contas` / WS `bills_scan` → `edp_reader.gravar`.

Detalhe (SQL por fonte, contexto de 3 h, bucketização, módulos do Planner): `.claude/context/architecture.md`.

## Estrutura

```
custom_components/energy_analytics/    a integração (24 .py + services.yaml + translations/ + www/)
  Analytics:  series.py fit.py* palette.py* tree.py labels.py energy_tree.py recorder_db.py
  Planner:    rules.py number.py switch.py entity_base.py planner_data.py holidays.py
              edp_reader.py bills_api.py bills_ha.py roi.py
              control.py control_calc.py sensor.py   (piso de SOC e fase da descarga)
  comum:      __init__.py config_flow.py const.py websocket.py        (* = não editar)
  www/panel.js          invólucro: barra de abas, monta as telas (H1)
  www/analytics.js      o painel original, movido sem mudança de lógica (invariantes 7b–11, H1)
  www/planner.js        abas Acompanhamento, Planner e Contas EDP (tabelas, regras, contas, upload)
  www/planner_sim.js    porte do sim.js do protótipo (paridade numérica)
  www/planner_day.js    resumo por faixa (dia/mês/ano) e curvas de SOC (Acompanhamento)
  www/echarts.esm.min.js   ECharts 5.6.1 ESM vendorizado (~1 MB, sem CDN; só o Analytics usa)
tests/                 test_*.py (unittest, sem HA) + js/sim.test.mjs (node --test) + fixtures sintéticas
hacs.json  pyproject.toml  README.md  .github/workflows/validate.yml
.claude/
  context/     conhecimento estável (arquitetura, invariantes, APIs do HA, árvore, host, decisões)
  agents/      3 agentes (front do painel, dados/backend, revisor de integração HA)
  skills/      4 skills (deploy, paridade, edição do painel, release)
  commands/    /ea-deploy /ea-verify /ea-logs /ea-parity /ea-release
  output/      saídas regeneráveis (gitignored)
```

Roteamento completo: **`.claude/HARNESS.md`**. Comece por lá em tarefa não-trivial.

## Contexto — leia conforme a tarefa

| tarefa | leia |
|---|---|
| qualquer coisa não-trivial | `.claude/HARNESS.md` |
| mudar cálculo, SQL ou UI (Analytics ou Planner) | `.claude/context/invariants.md` **(obrigatório)** |
| entender o fluxo / achar módulo | `.claude/context/architecture.md` |
| usar API do HA | `.claude/context/ha-apis.md` |
| entidades, cores, hierarquia | `.claude/context/energy-tree.md` |
| acesso, entrega, versões, HACS | `.claude/context/ha-host.md` |
| "por que isso é assim?" | `.claude/context/decisions.md` |

## Estado (conferido 2026-12-30 pelo `ha-mcp`)

**`v0.12.10` instalada e em uso**, pelo HACS, como repositório custom `mmastria/ha-energy-analytics`
(id `1319738301`), em HA **2026.12.3**. Instalada em 2026-12-30; último início do HA em
2026-12-30 10:49. Entry `01KZ02TX29DT3TPGX56BV0NC0G`, `state: loaded`, `options: {max_days: 15}`, sem
erro da integração no log.

- **18 entidades** `planner_*`, todas disponíveis em 2026-12-28: as 16 de regra + `sensor.planner_piso_soc` e
  `sensor.planner_fase_descarga`, que as automações da bateria seguem (ver `decisions.md`).
- Automação **"EDP / Lê Contas"** criada e ligada (última execução em 2026-12-23).
- **Toda versão precisa de release publicada no GitHub, não só de tag.** O HACS oferece a última
  *release*: entre a v0.4.0 e a v0.12.8 só houve tags, e ele seguia oferecendo a `v0.4.0`. Ver `ea-release`.
- O GitHub desativa o workflow `Validate` sozinho depois de um tempo sem atividade
  (`disabled_inactivity`), e aí nem o push o dispara. Reativar: `gh workflow enable Validate`.

O `/ea-verify` completo foi feito em 2026-08-02 (v0.1.1, só Analytics). Em 2026-12-30 só a ordem dos blocos do
Acompanhamento foi conferida no navegador.

## Ambiente

- **`uv` é obrigatório** (regra 10). `.venv` travado em **3.14.6** (mesma série do HA, que roda 3.14.10); `pyproject.toml`
  fixa `requires-python`, e `.python-version` + `uv.lock` são versionados. O `.venv` é descartável:
  `uv sync` refaz. Conferir/recriar: **`/ea-env`**.
- **Primeira (e única) dependência: `pypdf`** (leitura das contas em PDF), versão exata
  `pypdf==7.4.1` em `manifest.json` (`requirements`) **e** no grupo `dev` do `pyproject.toml`
  (`dependencies = []` segue vazio). O resto roda com as libs do HA (`sqlalchemy`, `voluptuous`);
  o venv local existe para **rodar e validar**, não para empacotar. Subir o `pypdf`: os dois lugares juntos.
- **A máquina de trabalho é só este repo.** O servidor do HA é acessado por MCP (`ha-mcp`, `ha-ssh`);
  não há caminho de arquivo do host para copiar ou comparar por md5 — o que vale é HACS × commit.
- `fit.py` é puro `math`/`statistics` — dá para exercitá-lo direto, mas **sempre** por
  `uv run python`.
- O oráculo de `/ea-parity` é uma implementação de referência que roda fora daqui
  (`~/wrk/homeassistant/analytics/`, `./localrun.sh`, porta 8766) — **outro repo, outro escopo**.
- Requisitos de runtime: HA **2026.7+**, painel de **Energia** já configurado (`grid`, `solar`,
  `battery`) e recorder em **PostgreSQL**.
