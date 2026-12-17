# Planner — design (2026-12-17)

Status: **aguardando aprovação**. Nada deste documento foi implementado.

## 1. Intenção

O estudo de energia de 2026 terminou num conjunto de regras de bateria aprovado como
**planejamento oficial** (artifact "Energia por faixa horária - regras da bateria", versão
"Planejamento oficial 17/12/2026"). Hoje esse planejamento é uma página estática com dados
congelados até 16/12. O Planner leva a mesma página para dentro do HA, como **primeira aba** do
painel Energy Analytics, com três ganhos:

1. **Dados vivos:** a simulação roda sobre o histórico real do recorder, no período escolhido.
2. **Uma fonte só para as regras:** os parâmetros ficam em entidades da integração, que as
   automações da bateria (próximo projeto) vão ler. Simular à vontade; **"Aplicar às regras"** é um
   botão explícito.
3. **Contas da EDP dentro do HA:** PDFs e XMLs em `/media/EDP`, um `contas.json` gerado sem
   dados pessoais, lido pelo Planner (R$) e disponível para automações futuras.

## 2. Objetivos, não-objetivos, anti-objetivos

**Objetivos**
- Aba **Planner** (1ª, aberta por padrão) e aba **Analytics** (2ª, o painel atual, intacto).
- Reproduzir no Planner exatamente o conteúdo do artifact: tabela de regras, tabela principal
  (faixas a–g × Alto/Médio/Baixo, somas com média diária entre parênteses, SOC médio, autonomia),
  "Estimado base anual (2026)" com e sem custo variável, notas.
- Simulação idêntica à do protótipo (`sim.js` do artifact) — mesma entrada, mesmos números.
- Leitura das contas: XML NF3e → texto do PDF; validação; `contas.json`; disparo automático pelo
  `folder_watcher` e manual por botão; envio de conta nova pelo próprio Planner.

**Não-objetivos**
- Alterar as automações da bateria (é o projeto seguinte; ele consumirá as entidades daqui).
- IA (local ou externa) na leitura das contas — decidido fora.
- Tarifa Hora Certa (2028); outras distribuidoras; outra instância (ver *Não-distribuição*).
- Mudar `fit.py`, `palette.py` ou o comportamento da aba Analytics.

**Anti-objetivos** (falharia mesmo funcionando)
- Qualquer `INSERT`/`UPDATE`/`DELETE` no recorder.
- Dado pessoal da conta (nome, CPF, endereço, telefone, e-mail, GPS, código de barras, débito
  automático) no repositório, no `contas.json` ou em log.
- "Aplicar às regras" sem confirmação, ou editar uma regra mudar o comportamento real da bateria
  sem o botão.
- Planner mostrando número diferente do protótipo para a mesma entrada sem explicação.

## 3. Restrições

- Regras duras do `CLAUDE.md` e invariantes de `.claude/context/invariants.md` continuam valendo.
  Em particular H1 (`set hass` só guarda referência), H2 (sem I/O bloqueante no loop), H4
  (SQL no executor do recorder, CPU no geral).
- **Exceções aprovadas pelo usuário em 2026-12-17:**
  1. A integração passa a **escrever fora do banco**: estado das próprias entidades de regra e
     arquivos em `/media/EDP`. O recorder continua **só SELECT**.
  2. **Primeira dependência:** `pypdf` (Python puro) em `requirements`, só para o fallback por PDF.
  3. **Repo público:** contas, `contas.json` e qualquer amostra real ficam fora do repositório.
- Instância: HA Supervised (Debian), `/media` do HA = `/usr/share/hassio/media` no host.
  `allowlist_external_dirs` já inclui `/media`. O upload da Mídia do HA **recusa PDF/XML**
  (`media_source/local_source.py` aceita só image/video/audio) — por isso o envio é pelo Planner.
- `folder_watcher` já instalado: entry `Folder Watcher /media/EDP`, padrões `*.pdf` `*.xml`,
  entidade `event.folder_watcher_media_edp`.
- Carga inicial já feita: 11 contas (2026-01 a 2026-11), 10 XMLs (o de janeiro veio vazio da EDP)
  e um `contas.json` gerado pelo protótipo do leitor, todas validadas.

## 4. Abordagens consideradas

| | onde | prós | contras |
|---|---|---|---|
| **A (escolhida)** | nova aba dentro do Energy Analytics | reaproveita painel, estáticos, WS, acesso ao recorder, deploy HACS | a integração deixa de ser só leitura (exceção 1) |
| B | integração separada | isolamento total | duplica toda a estrutura e o deploy |
| C | dashboard Lovelace com cards | sem código | a simulação de um ano hora a hora não cabe em template sensors |

Onde roda a simulação: **no navegador** (porte do `sim.js` do protótipo). Recalcula a cada edição
sem ida ao servidor; o backend só entrega dados. A alternativa (simular em Python) obrigaria um
round-trip por tecla e duplicaria a lógica que já foi validada em JS.

Onde ficam as regras: **entidades `number` (e um `switch`) da própria integração**, com estado
restaurado. Alternativa descartada: `input_number` criados à parte — exigiria a integração chamar
serviço de outro domínio e manter helpers que ela não controla.

## 5. Design

### 5.1 Abas

`panel.js` vira o invólucro com duas abas. **O código atual do Analytics não muda de lógica**: é
movido para `www/analytics.js` como está (invariantes 7b–11 e H1 preservadas), e o Planner nasce
em `www/planner.js`. A aba ativa fica no estado salvo do painel; o padrão é Planner. O ECharts só
é carregado quando a aba Analytics é aberta (o Planner não usa gráfico).

### 5.2 Tela do Planner

Mesma ordem e mesmo texto do artifact:
1. Selo "Planejamento oficial · versão de <data da última aplicação>".
2. **Regras** — tabela editável (valores do estudo como padrão). Cada edição recalcula tudo.
   Abaixo: **"Aplicar às regras"** (abre confirmação listando cada valor que muda, de → para) e
   **"Descartar edições"** (volta ao que está aplicado). Um aviso aparece quando há edição não
   aplicada.
3. **Período** — padrão: os últimos 365 dias completos até ontem; seletor De/Até
   (`MIN_DATE` como piso).
4. **Todos os dias** — tabela principal (somas com média diária entre parênteses, inclusive no
   Total do período; SOC e autonomia por faixa).
5. **Estimado base anual** — sem e com custo variável, e a diferença.
6. **Contas da EDP** — lista do `contas.json` (referência, período, kWh, total, origem XML/PDF,
   validação). Botões **"Enviar conta"** (PDF e/ou XML) e **"Ler contas novas"**. Conta com
   validação falha aparece "a conferir", fica fora do R$ e tem botão "Confirmar".
7. Notas (as mesmas do artifact, atualizadas ao período e às contas usadas).

Visual: segue o tema escuro do painel atual (variáveis de `STYLE`), não o tema claro do artifact.
Cores de grupo e de posto tarifário: as do artifact.

### 5.3 Entidades de regra (novas; plataformas `number` e `switch`)

Um device "Energy Analytics Planner"; `entity_category: config`; estado restaurado após restart.

| entidade | padrão | faixa |
|---|---|---|
| `number.planner_soc_meta` | 95 % | 50–100 |
| `number.planner_soc_minimo` | 5 % | 0–50 |
| `number.planner_capacidade` | 10 kWh | 1–30 |
| `number.planner_eficiencia_bateria` | 95,7 % | 80–100 |
| `number.planner_eficiencia_inversor` | 90,2 % | 80–100 |
| `number.planner_potencia_maxima` | 5 kW | 1–10 |
| `number.planner_inicio_descarga` | 18 h | 17–23 |
| `number.planner_p10_noite` | 75 % | 0–100 |
| `number.planner_folga_noite` | 20 % | 0–100 |
| `number.planner_p10_dia` | 50 % | 0–100 |
| `number.planner_folga_dia` | 0 % | 0–100 |
| `switch.planner_correcao_geracao_real` | ligado | — |
| `number.planner_fator_fora_ponta` | 0,830 | 0,3–2 |
| `number.planner_fator_intermediario` | 1,155 | 0,3–3 |
| `number.planner_fator_ponta` | 1,713 | 0,3–4 |
| `number.planner_fator_credito` | 0,702 | 0–2 |

O Planner lê os valores aplicados ao abrir. "Aplicar" envia todos de uma vez por
`energy_analytics/planner_apply`, que escreve nas entidades (uma única operação) e grava a data
de aplicação. **Nada consome essas entidades ainda** — isso é o projeto das automações.

### 5.4 Contrato WebSocket (novos)

| comando | entrada | saída |
|---|---|---|
| `energy_analytics/planner_data` | `from`, `to` | `d0`, `n` dias, `h` (por hora: rede, injetado, solar, carga, descarga, backup), `fc` (P10, P50, origem por dia), `util` (dia útil), `cost` (fatores por dia), `fixed`, `bills_used` |
| `energy_analytics/planner_rules` | — | valores aplicados + data da última aplicação |
| `energy_analytics/planner_apply` | todos os valores | ok + nova data (admin) |
| `energy_analytics/bills` | — | resumo do `contas.json` (sem itens) |
| `energy_analytics/bills_scan` | — | contas lidas agora, falhas (admin) |
| `energy_analytics/bill_confirm` | `referencia` | ok (admin) |

Envio de arquivo: `HomeAssistantView` `POST /api/energy_analytics/bills` (multipart, admin, até
10 MB, só `.pdf`/`.xml`). Grava em arquivo temporário, lê a referência do próprio conteúdo
(XML: `CompetFat`; PDF: mês de referência) e renomeia para `AAAA-MM.pdf|xml`. Arquivo com a mesma
referência e mesmo conteúdo é ignorado; com conteúdo diferente, é recusado com mensagem (sem
sobrescrever conta).

Serviço: `energy_analytics.ler_contas` (sem campos), chamado pela automação do watcher e pelo
botão.

### 5.5 Dados do `planner_data`

- **Horário**, do `statistics` (1 h), deltas de `sum`: `sensor.pwm_grid_energy`,
  `sensor.pwm_grid_exported_energy`, `sensor.inverter_input_yield_energy`,
  `sensor.batteries_total_charge`, `sensor.batteries_total_discharge`, e
  `sensor.djt_pvac_110_energy` + `sensor.djt_pvac_220_energy` (backup). As 5 primeiras vêm das
  prefs ao vivo do painel de Energia (como no Analytics); as de backup são hardcode da instância.
  Delta negativo vira 0 (é o que o protótipo fez; é reset, não fluxo).
- **Previsão de cada dia** = a da noite anterior:
  - se `states` tem os atributos `estimate10`/`estimate` do `sensor.solcast_pv_forecast_forecast_tomorrow`
    entre 17 h e 22 h do dia anterior → P10 e P50 reais;
  - senão, o `state` do `statistics` naquela janela. **Até 2026-11-24 esse state era o P10; a partir
    de 2026-11-25 é o P50** (constante datada em `const.py`, verificada contra a geração real);
  - o valor que falta é estimado pela razão P50/P10 por faixa de "P10 / geração de céu limpo do
    mês", calculada sobre os dias que têm os dois (mesma regra do protótipo).
- **Dia útil**: seg–sex menos feriados — lista fixa de feriados nacionais + de São Paulo (estado: 09/07; cidade: 25/01; decisão do
  usuário 2026-12-17: o comportamento da casa segue quem trabalha em SP) — em `holidays.py`.
- **Custo por dia**, do `contas.json`: preço do kWh consumido e do crédito (com tributos), bandeira
  por kWh, e calibração `fg`/`fx` = kWh da conta ÷ kWh do HA no período da conta. Dias depois da
  última conta: preços da última, `fg = fx = 1`; dias antes da primeira conta: preços da
  primeira, `fg = fx = 1`. O Planner mostra quantos dias usaram preço emprestado. `fixed` = CIP + demais itens fora de kWh das
  contas do período, proporcional aos dias. É o modelo do protótipo, trocando `bills.json` pelo
  `contas.json`.

### 5.6 Simulação

Porte do `sim.js` do artifact para `www/planner_sim.js`, sem mudança de lógica: piso noturno por
hora a partir do início de descarga, SOC da manhã pela geração prevista do dia inteiro, carga do dia
equilibrando casa e bateria pela previsão do dia corrigida pela geração real, pulmão acima da meta,
R$ convencional e Branca, autonomia só bateria nos circuitos de backup. "Estimado base anual" =
período simulado + média diária do último mês × dias que faltam para 365.

### 5.7 Leitor das contas

`edp_reader.py` — o protótipo já testado (11 de 11 contas validadas; o caminho PDF reproduziu os
10 XMLs em total, kWh, período e valores por categoria):
- XML NF3e primeiro; senão texto do PDF por `pypdf` (layout); senão "não lido".
- Validação: soma dos itens = total; kWh × tarifa = valor; continuidade de períodos.
- Sem dados pessoais. Reaproveita conta já lida quando o SHA-256 dos arquivos não mudou.
- Roda no executor **geral** (I/O de arquivo e parse); grava `contas.json` por arquivo temporário
  + `os.replace`. Notificação persistente com o resultado.
- Automação **"EDP / Lê Contas"** (criada pelo `ha-mcp` depois do deploy): gatilho
  `event.folder_watcher_media_edp` com `event_type` `closed`, espera 10 s sem novos eventos,
  chama `energy_analytics.ler_contas`. Modo `restart`.

## 6. O que fica para o construtor decidir

- Disposição fina da tela, textos de botão e mensagens, desde que o conteúdo do artifact esteja
  todo lá.
- Nome interno de funções e módulos.
- Formato exato do payload do `planner_data` (o do protótipo serve de referência).

## 7. Verificação

1. Checagem estática do repo (`py_compile`, `json.tool`, `node --check`).
2. **Paridade com o protótipo:** `planner_data` de 01/01 a 16/12/2026 + regras do estudo →
   mesmos números do artifact (tolerância 0,5 % nos kWh e R$ 5 no anual; a diferença esperada vem
   só da troca `bills.json` → `contas.json`). **Resultado (2026-12-17): kWh dentro de 0,5 %; o R$ anual
   ficou ≈ R$ 104 abaixo do artifact (Alto, janeiro) — diferença aceita, ver `decisions.md`.**
3. Leitor sobre as 11 contas reais de `/media/EDP`: 11 válidas, `contas.json` igual ao da carga
   inicial (exceto `gerado_em`).
4. `/ea-verify` (aba Analytics continua passando nos passos 1–5) + Planner abre, simula, aplica.
5. Envio de uma conta pelo botão → arquivo renomeado → watcher → `contas.json` atualizado.

## 8. Ajustes de documentação no repo

- `CLAUDE.md` e `decisions.md`: registrar as três exceções e a nova aba.
- `ha-host.md`: há acesso SSH ao host (MCP `ha-ssh`, leitura e comandos com aprovação); a regra 7
  ("não há acesso ao servidor") passa a dizer que a entrega continua sendo só pelo HACS.
- `architecture.md` e `ha-apis.md`: novos comandos, view de upload, serviço e entidades.
