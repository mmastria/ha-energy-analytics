# Energy Analytics

Painel do Home Assistant com quatro abas, todas lendo `states` e `statistics*` pela sessão do
**recorder** (**somente `SELECT`**):

- **Acompanhamento** (1ª aba) — um dia como aconteceu, por faixa horária, com a média estimada
  entre parênteses. Ver [Acompanhamento](#acompanhamento).
- **Planner** — simula as regras de carga/descarga da bateria sobre os dados horários
  reais, com preço do kWh vindo das **contas da EDP**; as regras ficam em 16 entidades
  `number`/`switch`. Ver [Planner](#planner).
- **Contas EDP** — as contas mês a mês, comparadas com a rede medida pelo HA. Ver [Contas EDP](#contas-edp).
- **Analytics** — sobrepõe **perfis diários de 24 h** das entidades do **painel de Energia**.

As seções de [Tela do Analytics](#tela-do-analytics) em diante descrevem o Analytics, que serve para comparar o **formato** do dia — quando a casa consome, não quanto no mês. Para os
totais por dia/mês/ano use o painel de Energia oficial do HA.

## Escopo — projeto pessoal, não distribuído

Este repositório é **público para que o HACS consiga baixá-lo**, não porque a integração esteja
pronta para outras instâncias. Ela **não está na loja default do HACS** e **não há intenção de
colocá-la** lá: só é instalável por quem adicionar a URL como repositório custom, de propósito.

Não é falta de polimento — são dependências duras do ambiente de origem:

| dependência | por quê trava a instalação em outro HA |
|---|---|
| **Recorder em PostgreSQL/TimescaleDB** | o SQL usa `DISTINCT ON` e o operador de regex `~`; numa instalação com o recorder padrão (**SQLite**) as consultas simplesmente falham. Portar não é objetivo |
| **Painel de Energia já configurado com `grid`, `solar` e `battery`** | a raiz `Total consumed` é derivada das 5 fontes; sem solar ou sem bateria a conta não fecha e o painel nasce vazio ou errado |
| **Volume e granularidade do recorder de origem** | o ajuste depende de `states` retidos com passo de 5 min por longos períodos; com a retenção padrão (10 dias) a maior parte da tela não tem dado |
| **Sem release de compatibilidade** | não há matriz de versões testada, migração de config nem suporte. Vale HA **2026.7+** porque é o que roda aqui, hoje |
| **Verificação de correção fora deste repo** | a única prova de que os números estão certos é a comparação com uma implementação de referência que roda na máquina do autor (`/ea-parity`). Terceiro não consegue reproduzi-la |

Consequência visível: no HACS a integração aparece com o placeholder cinza **"icon not available"**,
porque o domínio `energy_analytics` **não está registrado** em
[`home-assistant/brands`](https://github.com/home-assistant/brands) — e não será. Aquele PR só
hospedaria o ícone num CDN público, mas é registro público permanente de um projeto que não se
propõe a ser usado por terceiros. O ícone cinza é o custo aceito. Os PNGs em
`custom_components/energy_analytics/brand/` ficam guardados no repo e são **inertes** — o HACS não
os lê.

Sem suporte, sem issues respondidas, sem garantia de compatibilidade entre versões. Use como
referência de implementação, não como integração pronta.

## Instalação (HACS)

1. HACS → Integrações → ⋮ → **Repositórios personalizados**
2. URL `https://github.com/mmastria/ha-energy-analytics`, categoria **Integration** → Adicionar
3. Baixar **Energy Analytics** → **reiniciar o HA**
4. Configurações → Dispositivos e serviços → **Adicionar integração** → *Energy Analytics*

O painel aparece na barra lateral como **Energy Analytics** (visível só para administradores).
Em *Configurar* dá para mudar o **máximo de dias por consulta** do Analytics (default 60). O Planner
tem teto próprio de **366 dias** e não usa essa opção.

A integração declara a dependência **`pypdf`** (leitura das contas em PDF); o HA a instala sozinho
ao carregar a integração. As contas ficam em **`/media/EDP`** (precisa existir e ser gravável pelo HA).

Requisitos: HA **2026.7+**, painel de **Energia** já configurado (fontes `grid`, `solar` e
`battery`) e recorder em **PostgreSQL** — o SQL usa `DISTINCT ON` e o operador de regex `~`.
Nenhum deles é degradável: veja [Escopo](#escopo--projeto-pessoal-não-distribuído) antes de
tentar instalar noutra instância.

## Acompanhamento

Aba padrão: o que aconteceu num **dia, mês ou ano**, ao lado do estimado.

- Botões **Dia / Mês / Ano**, ◀ ▶ (andam na unidade escolhida), seletor da data e **Hoje**.
  O dia e o mês correntes se atualizam a cada 5 min.
- **Tabela** por faixa horária (**a**–**g** e total): grid, casa, solar, injetado, SOC, autonomia.
  Cada célula traz o **real** e, entre parênteses, o **estimado** para os mesmos dias: a média por dia
  da tabela Estatística no grupo do mês de cada dia. No dia, kWh do dia; no mês e no ano, a **média
  por dia** (o dia em andamento fica de fora). No ano, o cabeçalho junta os grupos.
- **Base histórica**: até 31/12/2026 é o período da aba Planner (padrão: últimos 365 dias). De 2027
  em diante é o ano de **2026**, com as regras aplicadas; mudar datas no Planner não altera o
  Acompanhamento, e o período padrão do Planner passa a ser 2026.
- **Agora** (abaixo do gráfico): valores ao vivo, relidos a cada 2 s do próprio HA — SOC, consumo da
  casa (saída do inversor + rede atrasa ~15 s; num salto da rede acima de 500 W, até 35 s), exportado e importado da rede, geração solar e carga/descarga da bateria.
- **Gráfico de SOC**: estimado (amarelo, ao fundo) e real (azul). Dia: de 00:00 a 24:00, estimado de
  hora em hora (média do grupo), real a cada 5 min (linha suavizada; o balão mostra o medido).
  Mês e ano: o **dia médio** do período, de 00:00 a 24:00 (média de cada horário).
  A linha do estimado usa a cor do grupo (Alto, Médio, Baixo) no dia e no mês; no ano, âmbar.
  **Mostrar grid** (ligado ao abrir) sobrepõe o grid estimado e o real em kWh por hora, com eixo
  próprio à direita, ajustado ao mínimo e máximo do período: linhas finas e tracejadas, magenta (real) e branca (estimado).
- Fonte: estatísticas de 5 min; dias que o recorder já purgou, e o ano inteiro (menos hoje), usam as
  de 1 h (cada hora vale meia para cada meia hora). O SOC real só existe desde que o sensor passou a
  ter estatística.
- Autonomia real: SOC real com o mesmo consumo médio de backup da Estatística.

## Planner

Segunda aba. Tema escuro do painel; textos em português. Seções, de cima para baixo:

1. **Selo** "Planejamento oficial · versão de <data da última aplicação>".
2. **Regras** — tabela editável (16 regras, valores de estudo como padrão; faixas e passos vêm do
   backend). Cada edição recalcula tudo no navegador. **Aplicar às regras** abre uma confirmação com
   cada valor que muda (de → para) e grava; **Descartar edições** volta ao aplicado. Valor fora da
   faixa ou **SOC mínimo ≥ SOC meta** mostra aviso, para a simulação e bloqueia o Aplicar (o backend
   também recusa).
3. **Período** — padrão: os últimos 365 dias completos, até ontem; De/Até com piso em 01/01/2024 e
   teto de 366 dias.
4. **Estatística** — tabela principal por faixa horária (kWh com média diária, R$ convencional e
   Branca, SOC, autonomia).
5. **Estimado base anual** — sem e com custo variável, e a diferença.
6. **Notas** — ajustadas ao período e às contas usadas (dias com preço emprestado, dias com lacuna).

Sem `contas.json` (ausente ou ilegível) o Planner mostra só kWh e um aviso, sem R$.

## Contas EDP

Terceira aba. Uma linha por mês de **01/2015 até o mês corrente**, do mais novo para o mais antigo; mês
sem conta mostra só a referência. Colunas: referência, período (dia/mês), kWh
(saldo — com `*` quando vem do crédito do mês anterior —, injetado, Usado do saldo, Grid, compensado, cobrado e crédito = novo saldo), total em R$,
origem (XML/PDF), validação, **Erro** (saldo ≠ crédito do mês anterior, cobrado ≠ Grid −
compensado, crédito ≠ saldo + injetado − compensado; com sinal, ignorando até 1 kWh) e **PDF**. **Inj-HA** / **Grid-HA** (`energy_analytics/bills_ha`): a rede do painel de
Energia no mesmo período da conta, com o dia da leitura dividido na hora cheia que melhor fecha a
comparação (a conta só traz a data); **Dif-Inj** = injetado − Inj-HA e **Dif-Grid** = Grid-HA − Grid
(negativo = perda em relação à EDP; vazio quando arredonda para zero). **Payback descontado pela inflação** (`energy_analytics/bills_roi`, só administrador): aparece se
houver `investimento.json` na pasta das contas (`{"data":"AAAA-MM","geracao":R$,"armazenamento":R$}`).
O IPCA vem da API pública SGS do Banco Central (consulta guardada por 12 h e copiada em `ipca.json`,
usada se o BCB não responder). Enquanto o IPCA do mês não sai, a conta nova usa a média dos 12
últimos, marcada com `*`. A aba relê tudo ao ser aberta e a cada 5 minutos; contas novas entram no
`contas.json` pelo serviço `energy_analytics.ler_contas` (chame-o por automação na pasta). **Enviar conta** (PDF e/ou XML) e **Ler contas novas**; conta com validação falha
aparece "a conferir", fica fora do R$ e tem **Confirmar**. **Ver PDF** (só administrador, e só nos
meses com PDF) abre o arquivo em outra janela por uma URL assinada pelo HA, válida por 60 s:
`GET /api/energy_analytics/bills/AAAA-MM.pdf`.

### Entidades de regra

Device **Energy Analytics Planner**, `entity_category: config`, valores guardados no `Store` da
integração (sobrevivem a restart). Escrever numa entidade e "Aplicar às regras" são o **mesmo
caminho** (`rules.async_aplicar`): valida, grava, atualiza as 16 entidades. A partir delas a
integração publica `sensor.planner_piso_soc` e `sensor.planner_fase_descarga`, que as automações da
bateria seguem; a integração em si **não escreve no inversor**.

| entidade | padrão | faixa |
|---|---|---|
| `number.planner_soc_meta` | 95 % | 50–100 |
| `number.planner_soc_minimo` | 5 % | 0–50 (precisa ficar abaixo da meta) |
| `number.planner_capacidade` | 10 kWh | 1–30 |
| `number.planner_eficiencia_bateria` | 95,7 % | 80–100 |
| `number.planner_eficiencia_inversor` | 90,2 % | 80–100 |
| `number.planner_potencia_maxima` | 5 kW | 1–10 |
| `number.planner_inicio_descarga` | 18 h | 17–23 |
| `number.planner_p10_noite` / `planner_folga_noite` | 75 % / 20 % | 0–100 |
| `number.planner_p10_dia` / `planner_folga_dia` | 50 % / 0 % | 0–100 |
| `switch.planner_correcao_geracao_real` | ligado | — |
| `number.planner_fator_fora_ponta` | 0,830 | 0,3–2 |
| `number.planner_fator_intermediario` | 1,155 | 0,3–3 |
| `number.planner_fator_ponta` | 1,713 | 0,3–4 |
| `number.planner_fator_credito` | 0,702 | 0–2 |

### Contas da EDP (`/media/EDP`)

Arquivos `AAAA-MM.xml` (NF3e, preferido) e/ou `AAAA-MM.pdf`, mais o índice **`contas.json`**, que a
integração gera. O índice **nunca** contém nome, CPF, endereço, telefone, e-mail, código de barras
nem dados de débito automático; as contas já lidas são reaproveitadas pelo SHA-256 dos arquivos.
Validação: soma dos itens = total, kWh × tarifa = valor, continuidade dos períodos.
O PDF é lido em dois layouts: o da NF3e (out/2025 em diante, mês como `OUT/2025`) e o anterior
(até set/2025, mês por extenso como `Agosto/2025`, com ou sem micro/minigeração); essas contas
antigas não têm XML.
De 2015 a jun/2017 há ainda o layout da Bandeirante, com tarifas sem tributos: os tributos são
rateados entre os itens na proporção do valor, e o total fecha com o da fatura.

- **Enviar conta** (botão) = `POST /api/energy_analytics/bills`. Só **administrador**, multipart com o
  campo `file`, só `.pdf`/`.xml`, até **10 MB**. O mês vem do **conteúdo**, não do nome enviado; o
  arquivo é gravado como `AAAA-MM.pdf|xml` **sem sobrescrever**. Resposta
  `{acao: "gravar"|"ignorar"|"recusar", referencia, mensagem}`:
  - `gravar` (200) — mês novo, ou o outro formato do mês (se já houver PDF e chegar o XML, o XML passa
    a prevalecer, e a mensagem avisa);
  - `ignorar` (200) — mesmo mês e formato, mesmo conteúdo;
  - `recusar` — mesmo mês e formato com **conteúdo diferente** (409, nada é sobrescrito; apague o
    arquivo antigo na pasta para substituir), arquivo ilegível/sem referência (409), não admin (403),
    extensão ou corpo inválido (400), maior que 10 MB (413), falha de gravação (500).
  O upload **não** regrava o `contas.json`: a tela chama `bills_scan` em seguida, ou a automação do
  watcher chama o serviço.
- **Serviço `energy_analytics.ler_contas`** (sem campos) — varre a pasta, regrava o `contas.json` e cria
  uma notificação persistente com o resultado. Pensado para a automação **"EDP / Lê Contas"**
  (`folder_watcher` em `/media/EDP`, evento `closed`, espera 10 s, modo `restart`), criada à parte.

## Tela do Analytics

- **Coluna esquerda** — as entidades do painel de Energia (fontes + devices), com **indentação
  pela árvore de consumo** (`included_in_stat`) e checkbox, todos **desmarcados**. Qualquer
  marcação/desmarcação refaz o gráfico.
- **`Total consumed`** é a **raiz** dos devices — o consumo da casa, o mesmo do painel de Energia.
  Não é entidade: é derivado das 5 fontes (ver abaixo). Os devices de topo são filhos dele.
- **`Σ filhos` e `(untracked)`** — todo nó com filhos ganha duas linhas derivadas, no nível dos
  filhos: `Σ filhos` **abre** a lista e `(untracked)` a **fecha**. Elas se comportam como qualquer
  entidade (regressão, descarte, total, média), mas só ficam **selecionáveis com o pai
  selecionado** — desmarcar o pai desmarca e trava as duas. Na raiz, o `(untracked)` é exatamente
  o **`Untracked consumption`** do painel de Energia.
- **Datas De → Até** — ambas iniciam **hoje** (fuso do HA); qualquer mudança refaz o gráfico.
  Janela permitida: **01/01/2024 → hoje**. As duas pontas se acompanham (mexer no `De` para frente
  empurra o `Até`; puxar o `Até` para trás puxa o `De`), sempre dentro da janela.
- **Triângulos ◀ ▶** — cada clique desloca **as duas datas** 1 dia, **preservando o intervalo**;
  ficam desabilitados na borda da janela.
- **`Agora`** — põe as duas datas em **hoje** e recarrega.
- **Setas ↑ ↓ do teclado nos campos de data** rolam de forma **contínua**: no segmento do dia,
  31/07 ↑ vira 01/08 e 01/01 ↓ vira 31/12 do ano anterior; no segmento do mês, 12 ↑ vira 01 do ano
  seguinte. (O `input[type=date]` nativo gira cada segmento dentro do seu pai; o painel detecta o
  estouro e reescreve a data.) Na borda da janela o passo simplesmente não anda.
- **Botões** `Pontos` / `Curva` / `Média` (on/off) e os seletores `Fonte` / `Ajuste`.
- **A seleção e a configuração voltam como estavam** na próxima vez que a tela abrir. As **datas
  não** são salvas: guarda-se a **distância em dias** entre elas, e ao abrir `Até` volta em **hoje**
  com `De` recuando essa distância.
- **Gráfico** — eixo X **sempre 1 dia**: grade fina a cada **5 min**, linha de grade destacada a
  cada **30 min**, rótulo a cada **hora** (00:00…24:00).

## Curvas = regressão, não interpolação

A linha desenhada **não passa pelos pontos**: os pontos são o dado observado e a curva é o
**ajuste por mínimos quadrados** (OLS) de um polinômio, calculado **por trecho** de subida /
descida / platô (`fit.py`):

1. **suavização** (mediana móvel → média móvel) usada **só para achar os limites** dos trechos;
2. **segmentação** por run-length do sinal da inclinação (diferença central), com **banda morta** —
   é o que separa o platô da madrugada da rampa do sol; trechos curtos são fundidos no vizinho;
3. **ajuste** por mínimos quadrados sobre os pontos **crus** do trecho, com `t = (x−x0)/(x1−x0)`
   em `[0,1]` (normalizar segura o condicionamento da Vandermonde até grau 5);
4. **grau escolhido por AICc** (`auto`) — R² sempre sobe com o grau, então tolerância de R² aceitava
   reta em rampa curva; trecho quase plano em relação à série toda tem grau limitado a 2;
5. **amostragem** a cada 2 min, com blend linear na fronteira entre trechos (curva contínua).

### Vazio = odômetro parado (delta 0)

Um sensor de energia **para de gravar** quando o valor não muda: o solar não tem linha nenhuma
entre 17:30 e 07:00, a secadora fica dias sem linha. Isso **não** é ausência de informação — é
consumo zero. Sem esse tratamento a curva do solar começava às 07:00 e terminava às 17:30.

Todo bucket vazio é preenchido com **0** — não houve consumo. O
preenchimento não inventa dado **antes da primeira amostra** da entidade nem **depois de agora**
(por isso a curva de hoje termina no horário atual).

### Contexto de 3 horas COM DADO (curva completa de 00:00 a 24:00)

O ajuste de cada dia enxerga, além do dia, **3 horas com dado de cada lado** — não é um recorte de
relógio: a busca anda para fora somando **horas distintas que tenham amostra** (até 12 h de área de
busca). Sem isso o primeiro e o último trecho nascem e morrem dentro do dia e a curva sai cortada.

Esses pontos de contexto servem **só ao cálculo**: não são desenhados, não entram na escala
vertical, não mudam o eixo horizontal e não entram no `total` do dia. No painel de equações um
trecho que começa/termina fora do dia aparece com o prefixo `d−1` / `d+1`.

O **desenho** de cada trecho é limitado ao envelope dos pontos **mantidos** daquele trecho (±5 %):
polinômio de grau alto dispara nas bordas. Os `coef` e o `r2` são os do ajuste, **sem** esse recorte.

### Pontos descartados

Depois do primeiro ajuste, o ponto cujo **resíduo** contra a curva do próprio trecho passa de
`max(3·σ_res, 5 % da amplitude do dia)` é **descartado** (`σ_res` = MAD dos resíduos, robusto; no
máximo 20 % dos pontos de um trecho). O trecho é então **reajustado sem ele**. Um ponto descartado:

- sai do **reajuste** daquele trecho;
- **não entra na escala** do eixo Y (nem ele, nem a curva do dia — o envelope dela o conteria);
- **continua na média** entre dias: a média é a média dos DADOS, não do ajuste;
- continua **desenhado**, como **anel vazado**, e é contado no rodapé.

Medido em 12 dias (5 min): rede 170/3456 descartados, solar 96/3456 (pico real de 0,593
**mantido**), geladeira 309/3456 (ciclo liga/desliga: σ_res minúsculo no platô).

> Os três botões (`Pontos`, `Curva`, `Média`) são **só aparência**: nenhum deles altera número
> algum. A linha de média é sempre a regressão da média — desligar `Curva` esconde as curvas dos
> dias e não toca nela.

## Escala vertical — travada, com dois regimes

A régua vertical **não muda** ao ligar/desligar `Curva` ou `Média`, ao trocar de **fonte** nem ao
mudar o **grau**: comparar dois desenhos exige a mesma régua. Ela é recalculada quando mudam as
**datas**, as **entidades** ou o botão **`Pontos`**:

| `Pontos` | régua calculada sobre | base |
|---|---|---|
| ligado | pontos **mantidos** + média (pontos e curva) | zero quando os dados são ≥ 0 e chegam perto dele; senão zoom no intervalo |
| desligado | **curvas dos dias + curva da média**, estejam elas visíveis ou não | folga de ≥ 8 % do intervalo nas **duas** pontas |

## Sobreposição de dias

| dia | `d` (mais recente) | `d−1` | `d−2` e `d−3` | `d−4` ou mais |
|---|---|---|---|---|
| opacidade | 100 % | 80 % | 60 % | 40 % |

`d` é a data mais recente **da seleção**, não a de hoje. Há ainda uma **curva média** por entidade
sobre todos os dias (média ponto a ponto no backend, depois regredida) — mesma cor, sem
transparência, traço mais grosso. Ligada por default quando o intervalo tem mais de 1 dia.

## Cores

Cor do device = `getGraphColorByIndex(i)` com `i` = **posição em `device_consumption`** das prefs
do painel de Energia — presa à entidade, nunca à ordem do gráfico. Fontes usam as CSS vars
`--energy-*-color` do HA (solar `#ff9800`, bateria out/in `#4db6ac`/`#f06292`, rede in/out
`#488fc2`/`#a280db`). Rótulos seguem o `getStatisticLabel` do HA: `name` das prefs →
`friendly_name` → derivação do `entity_id`.

Reordenar os devices no painel de Energia **troca todas as cores** — é a mesma regra do HA.

## Fonte

As entidades do painel de Energia são **odômetros** (`total_increasing`, kWh acumulado).

| Fonte | tabela | bucket |
|---|---|---|
| `states (5 min)` | `states` + `states_meta` | 5 min (último `state` do bucket) |
| `statistics_short_term (5 min)` | `statistics_short_term` | 5 min |
| `statistics (1 h)` | `statistics` | 1 h |

O que se plota é **sempre o `delta`**: a energia **no** bucket = valor − valor do bucket
anterior. É a única leitura sobreponível dia a dia e a única em que a média tem sentido — o valor
cru do odômetro cresce centenas de kWh entre dias e nenhuma curva cairia no mesmo eixo.

Nas fontes `statistics*` o delta vem da coluna `sum` (odômetro canônico, imune a reset) e **não** é
clampado — export e carga de bateria são negativos legítimos. Em `states` vem do próprio `state`,
com clamp em 0 (reset do contador viraria um negativo enorme).

O `lag` do primeiro bucket é ancorado na **última amostra antes da janela** (lookback de 1 dia),
senão o primeiro bucket de cada janela perderia o delta.

## `Total consumed` — a raiz

Nem `Total consumed` nem `Untracked consumption` existem como sensor: o HA os deriva no frontend a
partir das 5 fontes. Aqui a conta é a mesma:

```
used_solar   = max(0, solar − exportado − carga)        solar que a casa consumiu
grid_to_batt = max(0, carga − max(0, solar − exportado))  rede que foi para a BATERIA
consumed     = (rede − grid_to_batt) + used_solar + descarga
```

A parcela **rede → bateria** sai do consumo: ela não foi consumida pela casa, e deixá-la dentro
inflaria o `untracked` justamente nas horas de carga via rede.

⚠️ Esses `max(0, …)` são **não-lineares** e o HA os avalia na resolução **horária** dele. Aqui são
avaliados no **bucket do painel**: na fonte `statistics (1 h)` o número bate **exato** com o painel
de Energia; nas fontes de 5 min pode divergir, porque `Σ max(0, x₅ₘᵢₙ) ≥ max(0, Σ xₕₒᵣₐ)`.
Divergência ali é esperada, não bug.

Como os devices de topo são os filhos da raiz, o `(untracked)` dela cai da mesma conta
`pai − Σ filhos` — é o `Untracked consumption` do HA, sem caso especial.

## Séries derivadas (`Σ filhos` / `(untracked)`)

Nascem no **backend**, sobre a grade já preenchida e **antes** da divisão por dia — a curva é
regressão do `fit.py`, que roda no servidor. Com isso elas percorrem exatamente o mesmo caminho de
qualquer entidade: contexto de 3 h, ajuste, descarte por resíduo, total e média entre dias.

A soma é dos **filhos diretos**. Somar a subárvore inteira contaria o neto duas vezes — uma na
soma do pai dele, outra na do avô; o neto já aparece na `Σ filhos` do próprio pai, que por sua vez
é um dos termos da soma do avô.

`pai − Σ filhos` **não é clampado**: negativo significa árvore mal configurada ou sensor errado, e
zerar isso esconderia o problema. Pai e filhos são consultados mesmo sem estarem selecionados —
alimentam a conta sem virar série desenhada.

No gráfico, `Σ filhos` herda a cor do pai com **traço tracejado** (sem isso as duas linhas seriam
indistinguíveis) e `(untracked)` usa o cinza `#9e9e9e` de "não monitorado" do HA. Com a `Σ` ligada,
o tooltip ganha na última linha `Δ (pai, Σ filhos)`.

## API (WebSocket)

Comandos do **Planner** (todos exigem sessão autenticada; os marcados *admin* recusam não-admin):

| comando | entrada | saída |
|---|---|---|
| `energy_analytics/planner_rules` | — | `{valores{}, aplicado_em, tabela[{key,kind,default,min,max,step,unit}]}` |
| `energy_analytics/planner_apply` *(admin)* | `valores{}` (parcial ou completo) | `{aplicado_em, valores{}}`; inválido → erro `invalid_rules` com `error.erros[]` (lista) e `error.message` (junta com `; `) |
| `energy_analytics/planner_data` | `from`, `to` (AAAA-MM-DD; invertidos são trocados) | ver abaixo; erros `invalid_date`, `invalid_request` (acima de 366 dias), `energy_not_configured` |
| `energy_analytics/planner_days` | `from`, `to` (opcionais, default hoje; até um ano) | `{today, days: [{date, ate_min, fonte, slots[48], soc?}]}`; cada slot de 30 min é `null` ou `[rede, injetado, solar, carga, descarga, soc]`; `soc` (curva `[[minuto, %]]`) só no pedido de um dia |
| `energy_analytics/bills` | — | `{contas[], falhas[], erro}` — `contas.json` sem `instalacao`/`nota_fiscal`; `erro` = `null`\|`"ausente"`\|`"ilegivel"` (não é erro do WS) |
| `energy_analytics/bills_scan` *(admin)* | — | `{lidas_agora[], falhas[], total}`; pasta inacessível → erro `bills_unavailable` |
| `energy_analytics/bill_confirm` *(admin)* | `referencia` (`AAAA-MM`) | `{referencia, confirmada: true}`; mês fora do índice → erro `not_found` |

`planner_data` devolve
`{d0, n, h, fc, util, cost, fixed, bills_used, borrowed_days, gaps, aviso_contas}`:

- `h` — `24·n` linhas (hora a hora desde 00:00 de `d0`), cada uma
  `[rede importada, rede exportada, solar, carga da bateria, descarga da bateria, circuitos de backup]`
  em kWh (delta de `statistics`; delta negativo vira 0);
- `fc` — por dia `[P10, P50, origem]`, `origem` ∈ `"attrs"` (P10/P50 reais dos atributos) \|
  `"estado"` (só o `state` gravado; o outro valor é estimado pela razão P50/P10) \| `"mediana"` (dia sem
  previsão: mediana do mês). Até 2026-11-24 o `state` do Solcast no `statistics` era o P10; desde
  2026-11-25 é o P50;
- `util` — por dia, 1 = dia útil (seg–sex menos feriados nacionais, do estado e da cidade de São Paulo);
- `cost` — por dia `[fg, fx, c, i, bc, bi]` (calibração e preços da conta) ou `null` sem contas;
  `fixed` — custo fixo por dia ou `null`; `bills_used` — referências usadas;
  `borrowed_days` — dias que usaram preço emprestado de outra conta;
- `gaps` — dias com hora sem linha no `statistics` ou com previsão pela mediana (horas faltantes valem 0);
- `aviso_contas` — texto quando falta ou é parcial o R$, senão `null`.

Comandos do **Analytics**:

- `energy_analytics/tree` → `{nodes[{entity,label,color,depth,group,children}], sources[],
  max_days, min_date, today}`. Nó com filhos gera duas linhas extras, que trazem também
  `{parent, synthetic: "sum"|"untracked"}` e cujo `entity` **não é um `entity_id`**:
  `sum:<pai>` (soma dos filhos **diretos**) e `untracked:<pai>` (pai − essa soma).
- `energy_analytics/series` — `{entities[], from, to, source, degree}` →
  `{step_min, sample_min, days[], unit, degree,
  series[{entity, day, points[[min,val]], curve[[min,val]], dropped[], segments[], total}],
  means[{entity, points, curve, segments, days}], missing[], dropped_total}`;
  cada `segment` = `{x0, x1, direction: up|down|flat, n, degree, coef[], r2, equation, t}`.

## Arquivos

```
custom_components/energy_analytics/
  __init__.py       painel + estáticos + comandos WS + view de upload + serviço + plataformas
  config_flow.py    instância única; opção max_days
  const.py          domínio, URLs do painel, VERSION, nomes das tabelas, MIN_DATE, constantes do Planner
  rules.py          as 16 regras: tabela, validação, Store, aplicação (caminho único de escrita)
  number.py switch.py entity_base.py   entidades de regra (espelham o Store)
  planner_data.py   horas, previsão Solcast, custo por dia (planner_data)
  holidays.py       dia útil (feriados nacionais + estado/cidade de São Paulo)
  edp_reader.py     leitor das contas (XML NF3e, PDF por pypdf) e contas.json
  sensor.py control.py control_calc.py   piso de SOC e fase da descarga em tempo real
  bills_ha.py       rede medida pelo HA no período de cada conta
  roi.py            payback descontado pela inflação (IPCA)
  bills_api.py      upload (view), serviço ler_contas, confirmação
  services.yaml     o serviço ler_contas
  energy_tree.py    árvore lida AO VIVO do manager do painel de Energia
  recorder_db.py    SELECT pela sessão do recorder (executor do recorder)
  series.py         SQL (bucket + lag ancorado), bucketização 24 h e média entre dias
  fit.py            segmentação subida/descida + regressão polinomial (OLS) por trecho
  tree.py           árvore plana com depth + cor
  palette.py        cores do HA
  labels.py         getStatisticLabel do HA
  websocket.py      comandos tree, series, planner_* e bills*
  www/panel.js      invólucro: barra de abas e montagem das telas
  www/planner_day.js   resumo por faixa (dia/mês/ano) e curvas de SOC (Acompanhamento)
  www/analytics.js  UI do Analytics (custom element + Shadow DOM)
  www/planner.js    UI do Planner
  www/planner_sim.js   simulação das regras (roda no navegador)
  www/echarts.esm.min.js   ECharts 5.6.1 vendorizado (sem CDN, funciona offline)
```

## Notas

- **Somente leitura sobre o banco**: a integração só emite `SELECT` — nenhum `INSERT`/`UPDATE`/`DELETE` em
  lugar nenhum. Ela escreve apenas fora dele: o `Store` das regras, as entidades do Planner e os
  arquivos de `/media/EDP`. (O `read_only=True` do `session_scope` apenas dispensa o commit; o próprio HA
  documenta que ele não impede escrita, então a garantia aqui é o código, não a flag.)
- O SQL roda no executor do **recorder**; a regressão (centenas a milhares de ajustes por
  consulta) roda no executor **geral** — junto, o fit seguraria a gravação de estados do HA.
- Intervalos grandes × muitas entidades custam tempo de recorder. `max_days` é o freio (no
  Analytics; o Planner tem o teto próprio de 366 dias).
- Este repo é público: nenhuma conta real (PDF, XML, `contas.json`) nem dado pessoal entra nele.
  As fixtures de teste são sintéticas.
- Testes: `uv run python -m unittest discover -s tests -v` e `node --test` (partes puras, sem HA).
