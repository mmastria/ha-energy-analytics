# Decisões travadas — não reabrir sem pedido do usuário

| decisão | escolha | por quê |
|---|---|---|
| Veículo | HACS `category: integration` + painel custom na sidebar | **O HACS não tem categoria "dashboard"**. As alternativas — card Lovelace (`plugin`) e add-on do Supervisor — não entregam um item de sidebar com acesso ao recorder |
| Alcance | **Só a instância "Arua" (pessoal)** | hardcodes de instância podem ficar; sem PR no `home-assistant/brands`, sem intenção de entrar na loja default do HACS — ver *Não-distribuição* abaixo |
| Ícone no HACS | **placeholder cinza aceito** | corrigir exige PR no `home-assistant/brands`, que é divulgação pública permanente de um projeto que não se propõe a terceiros |
| Fonte de dado | **sessão do recorder** (`session_scope`) | sem `psycopg` no `manifest.json`, sem segunda credencial — é o que torna seguro publicar o repo |
| ECharts | **vendorizado** em `www/echarts.esm.min.js` (5.6.1, ~1 MB) | sem CDN: o painel funciona offline e não depende de terceiro no runtime da casa |
| Contrato do WS | documentado no `README.md` e em `ha-apis.md` | não há rota de docs viva a manter em sincronia |
| SQL | **Postgres-only** (`DISTINCT ON`, operador `~`) | o recorder é TimescaleDB/Postgres; portabilidade para SQLite não é objetivo |
| Planner no painel | **nova aba (abordagem A)**: `panel.js` vira invólucro, o painel atual vai para `analytics.js` sem mudar de lógica | as alternativas B (painel/integração separados) e C (misturar na tela do Analytics) duplicariam registro de painel e sidebar, ou arriscariam as invariantes 7b–11 do Analytics |
| Onde simula | **no navegador** (`planner_sim.js`, porte do `sim.js` do protótipo) | cada edição de regra recalcula na hora, sem ida ao servidor; o backend só entrega dados (`planner_data`) e guarda as regras |

## Não-distribuição — decidido em 2026-08-02

**A integração não deve ser publicada nem tornada instalável por terceiros.** Não é pendência de
polimento: o alvo é uma instância só.

Três coisas distintas, que se confundem com facilidade:

| ato | o que faz | status |
|---|---|---|
| repo público no GitHub | permite ao HACS baixar por URL como **repositório custom** | **feito, e necessário** — o HACS não baixa de repo privado sem token |
| PR em `home-assistant/brands` | hospeda `icon.png`/`icon@2x.png` num CDN público, indexados pelo domínio | **não fazer** |
| PR em `hacs/default` | lista na **busca do HACS** para todo mundo — é isto que publica de fato | **não fazer** |

Só o terceiro distribui. O segundo apenas conserta o ícone, mas cria registro público permanente no
repo do Home Assistant, revisado por mantenedor — divulgação sem contrapartida, já que o projeto não
serve a outro ambiente.

**Por que não serve** (o que quebra noutra instância, não o que falta):

- **Recorder Postgres/TimescaleDB obrigatório** — `DISTINCT ON` e `~` não existem no SQLite, que é
  o default do HA. Porte fora de escopo (decisão *SQL* na tabela acima).
- **Painel de Energia com `grid` + `solar` + `battery`** — a raiz `Total consumed` é derivada das 5
  fontes; faltando solar ou bateria a conta não fecha.
- **Retenção longa de `states` com passo de 5 min** — com os 10 dias default a tela nasce quase
  vazia.
- **Sem matriz de compatibilidade, sem migração de config, sem suporte.** HA 2026.7+ porque é o que
  roda aqui.
- **O oráculo de `/ea-parity` roda fora deste repo** (`~/wrk/homeassistant/analytics/`, porta 8766).
  É a única prova de correção dos números e terceiro não reproduz.

Efeito colateral aceito: o placeholder cinza **"icon not available"** no HACS. Vem de
`https://brands.home-assistant.io/_/energy_analytics/icon.png`, que responde **HTTP 200** com a
imagem de placeholder para domínio não registrado — por isso não aparece erro nenhum no console.
Os PNGs em `custom_components/energy_analytics/brand/` são **inertes**: o HACS resolve o ícone pelo
domínio contra o CDN, nunca lendo arquivo do repositório. Ficam ali só como fonte, caso a decisão
mude.

Registrado no `README.md` na seção **Escopo**, para quem chegar pelo GitHub.

## Estado de verificação (2026-08-02, `v0.1.1`)

**Runtime provado por completo**, passos 1–5 do `/ea-verify`: entry `loaded`; painel na sidebar com
`mdi:chart-bell-curve-cumulative` e `require_admin`; `energy-analytics-panel` monta com shadow root
e `_hass`; `tree` devolve as 33 linhas com a indentação da árvore; `series` desenha (192 pontos em
1 dia parcial, 288 num dia completo) com eixo 00:00–24:00 e descarte no rodapé; ◀ ▶ deslocam as
duas datas e redesenham; console sem erro do painel; reload 2× sem `Overwriting panel` (H3).

Regressão da v0.1.1 confirmada no navegador: campo de data vazio + clique em ▶ não lança nada e não
desloca (invariante 8b).

Ruído conhecido e **alheio a este projeto**: o console do HA acusa
`Failed to fetch dynamically imported module: /www/community/lovelace-card-mod/card-mod.js` e um
`InvalidStateError` de transição do frontend. É o card-mod, outra integração do HACS.

## Exceções de 2026-12-17 (Planner) — aprovadas pelo usuário

Três regras que valiam sem exceção até aqui passam a ter uma, **só estas**:

1. **A integração agora escreve fora do banco.** Antes: "nada de escrita, nunca". Agora: continua
   **somente `SELECT` no recorder**, mas grava (a) as **16 entidades de regra** `number`/`switch` +
   o `Store` `energy_analytics.planner`, e (b) arquivos em **`/media/EDP`**: contas enviadas
   (`AAAA-MM.pdf|xml`, sempre sem sobrescrever) e o índice `contas.json` (`.tmp` + `os.replace`).
   Nada disso consome ainda: as entidades são insumo de automações futuras.
2. **Primeira dependência: `pypdf`** (contas em PDF). Antes: `requirements: []`. Agora
   `pypdf==7.4.1`, a mesma versão exata em `manifest.json` e no grupo `dev` do `pyproject.toml`.
   O PDF é o caminho de reserva: o XML NF3e é lido primeiro e vence.
3. **Repo público com as contas reais fora dele.** O repo segue público (HACS exige); nenhum
   PDF/XML/`contas.json` real, CPF, nome, endereço ou IP entra em commit, e as fixtures são
   sintéticas. `contas.json` não guarda dado pessoal. Isso **não** muda a *Não-distribuição*.

### Decisões de execução (rulings das revisões)

- **Teto próprio do Planner:** `PLANNER_MAX_DAYS = 366`, independente do `max_days` das opções
  (que é do Analytics). Período padrão: **365 dias terminando ontem**. O front espelha a constante.
- **Upload — dois formatos do mesmo mês:** se já existe o outro formato (PDF × XML), o envio é
  **aceito** e o XML prevalece sobre o PDF (a mensagem avisa). Mesmo formato com conteúdo
  **diferente** é **recusado (409)**. A gravação é *no-clobber*: `os.link` do temporário para o
  destino (sem sobrescrever; se o FS não suporta hard link, ex. SMB/exFAT, cai para `open(…, "xb")`).
- **Colunas de `h` em `planner_data`:** `[rede importada, rede exportada, solar, carga da bateria,
  descarga da bateria, soma dos circuitos de backup]` — a ordem do `sim.js` do protótipo, não a
  dos rótulos do brief. `fc[i][2]` (origem) é **string**: `"attrs"` | `"estado"` | `"mediana"`.
- **Paridade numérica com o protótipo (mantida de propósito):** o protótipo — e portanto os números
  do plano oficial — deixa a energia **acima do SOC meta** (recarga até 100 %) ser descarregada
  **antes** da hora de início da descarga; o piso por hora só vale a partir dela. Parece folga, é
  o comportamento de referência; **não "consertar"** sem falar com o usuário.
- **Hassfest:** o serviço `ler_contas` é registrado em `async_setup_entry` (não em `async_setup`);
  o hassfest pode avisar. **Verificar no deploy**; não é erro de runtime.
- **Feriados** moram em `holidays.py` (função pura), não em `const.py` como o spec dizia.
- **Troca da Solcast:** até 2026-11-24 o `state` de `sensor.solcast_pv_forecast_forecast_tomorrow` no
  `statistics` é P10; desde 2026-11-25, P50 (`const.SOLCAST_STATE_IS_P50_FROM`).

### Pendências conhecidas (menores, adiadas)

- Temporários `.upload-*` órfãos (processo morto no meio do envio) não são varridos.
- A varredura recalcula o SHA-256 de **todos** os arquivos a cada leitura (barato com ~11 contas).
- Acessibilidade do diálogo do Planner: sem Esc, sem armadilha de foco, abas sem `role=tab`.
- Campo numérico vazio mantém o valor antigo enquanto "Aplicar às regras" continua habilitado.
- Sem nova tentativa se o `import()` de uma aba falha.
- `aviso_contas` aparece duplicado (backend e notas da tela).
- `esc()` não é aplicado a `dmy`/`res.total` no HTML montado (M3): dados vêm do backend/simulação, não de usuário, mas vale fechar.

## Calibração da conta de janeiro — aceita em 2026-12-17

A paridade do Planner (01/01–16/12/2026) deu R$ 2.993,79 / 3.358,62 (sem / com custo variável) contra
R$ 3.097 / 3.464 do artifact: ≈ R$ 104 a menos, **todo no grupo Alto (janeiro)**. Causa: a conta de janeiro
cobre 24/12–26/01 (33 dias, 829 kWh). O protótipo lançava 26/33 dela à mão, supondo consumo uniforme
(`fg` ≈ 1,065); o leitor calibra contra o HA nos 33 dias reais (`fg` = 0,874), e 25–31/12 consumiram
≈ 48 kWh/dia de rede (o dobro da média da conta). Reproduzido: com o `fg`/`fx` de janeiro do protótipo o
Alto volta a R$ 1.214,06 / 1.301,19 (+R$ 103,9 / +101,8); Médio e Baixo não mudam.
**Decisão:** manter a calibração pela janela inteira da conta (mais fiel à fatura). A tolerância de R$ 5 do
spec §7 não vale para janeiro; custo fixo bate (R$ 141,69 contra ≈ R$ 133 + trecho após a última conta).

## Python local: mesma série do HA, patch pode divergir — 2026-12-17

O HA roda 3.14.10; o uv só baixa até 3.14.7 para macOS (arm64), então o `.venv` fica em 3.14.6
(`.python-version`). Aceito: é a mesma série 3.14 e a integração não usa nada que mude entre patches.
Quando o uv oferecer o patch do HA, o `/ea-env` recria o `.venv` nele.

## Controle da bateria pelo Planner — 2026-12-17 (versão 0.6.0)

O usuário autorizou ligar as regras do painel às automações da bateria (antes era "projeto separado").
Escolha: **idêntico ao simulador**. `control_calc.py` é o porte puro de `Sd` e `floorAt` do `planner_sim.js`
(testado em `tests/test_control_calc.py`); `control.py` o roda em tempo real (perfil de consumo e nascer do
sol do histórico de 365 dias, recalculado às 03:40; previsão P10/P50 dos sensores Solcast de hoje e de
amanhã; recalcula a cada hora cheia, ao mudar a previsão e ao mudar uma regra).
Publica `sensor.planner_piso_soc` (% , arredondado para cima em 0,1) e `sensor.planner_fase_descarga`
(`dia` | `noite` | `sem_dados`). A integração **não escreve no inversor**: quem aplica é a automação
"Planner / Aplica Controle da Bateria" (criada por ha-mcp), que coloca o piso em
`number.inverter_backup_power_soc` e a potência máxima do Planner em `number.inverter_maximum_discharging_power`.
Consequência assumida: o simulador só libera a descarga tarde da noite (≈22 h–6 h), não na ponta 18–21 h.
Sem previsão ou sem perfil, o piso é o SOC meta (não descarrega).


## Automações da bateria passam a seguir o Planner — 2026-12-17

Autorizado pelo usuário ("pode ajustar todas as automações necessárias e criar/excluir"). Backup do estado anterior: `.git/backup_bateria_2026-12-17.json` (restaurar com `ha_config_set_automation`).

- **1745447918412 "Ajusta Descarga pelo Consumo"** (alterada): gatilhos extras em `sensor.planner_piso_soc`/`sensor.planner_fase_descarga` e no start do HA; `number.inverter_backup_power_soc` = piso do Planner sempre; potência máxima de descarga = min(alvo, `number.planner_potencia_maxima`×1000) só na fase noite com SOC > piso, senão 0. Saíram: reserva 30 %, corte `forecast_min`, janelas 19h/08h.
- **1745347845684 "Ajusta Carga pelo Consumo"** (alterada): SOC máximo = `number.planner_soc_meta`; teto de potência = `number.planner_potencia_maxima`×1000.
- **1744157906611 e 1731721485610 "Para Descarga por Previsão"** (removidas): previsão fraca já eleva Sd e, portanto, o piso.
- Helpers removidos: `forecast_min`, `batteries_reservation`, `batteries_backup_power_soc_max` (também tirados do dashboard areas e da modificação "Batteries" do Device Tools). Mantidos: `batteries_inject`, `batteries_set_manual` (chaves mestras), `inverter_target_discharging_delta`, "Desliga Injeção" e `script.batteries_reseta_configuracao`.
- Verificado em 2026-12-17 23:10: piso 95 → 78,3 % após 23h, `backup_power_soc` seguiu o piso, descarga máxima 0 W com SOC 49 % < piso (comportamento esperado: só descarrega quando o piso cai abaixo do SOC).
