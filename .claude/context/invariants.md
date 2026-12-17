# Invariantes — quebrar qualquer um destes regride o painel em silêncio

Cada uma nasceu de um bug real. A numeração é fixa e citada pelo nome em skills, agentes e
comandos — **não renumere**.

## Dados (backend)

**1. SOMENTE LEITURA.** A integração só emite `SELECT`. Nenhum `INSERT`/`UPDATE`/`DELETE`, em
lugar nenhum, jamais. O alvo é o **recorder de produção**.
Exceção aprovada em 2026-12-17: escrita **fora do banco** (Store/entidades do Planner e arquivos em
`/media/EDP`) — ver `decisions.md`. O recorder segue só `SELECT`.
⚠️ `session_scope(read_only=True)` **NÃO** é barreira de escrita — o próprio HA documenta que ele
só sinaliza que a sessão dispensa commit. A garantia aqui é o **código**, não a flag.

**2. Cor = posição em `device_consumption`.** `palette.device(i)` com `i` = índice do device nas
prefs do painel de Energia (é o `getGraphColorByIndex` do HA). A cor está presa à **entidade**,
nunca à ordem do gráfico. Reordenar os devices no painel de Energia troca TODAS as cores — é a
mesma regra do HA, não é bug.

**3. Odômetro ≠ potência.** As entidades são `total_increasing` em kWh. `delta` (default) é o que
se sobrepõe; `raw` é inspeção. **Não "corrigir" delta negativo nas fontes `statistics*`** (export e
carga de bateria são legitimamente negativos). O clamp em 0 existe **só** na fonte `states`, onde
o negativo é reset de contador.

**3b. Vazio em `states` = odômetro parado, não falta de dado.** Todo bucket sem linha é
preenchido com **0** — não houve consumo. Sem isso a curva do solar começava às 07:00 e terminava
às 17:30. Não preencher **antes da primeira amostra** da entidade (não há âncora) nem **depois de
agora**.

**3c. Contexto = `EXT_HOURS` horas COM DADO de cada lado** (`_with_context`), não recorte fixo de
relógio: anda-se para fora somando horas DISTINTAS que tenham amostra, dentro de `EXT_SEARCH_SEC`.
Esses pontos **não** são desenhados, **não** entram na escala (o front descarta `x<0` e `x>1440`)
e **não** entram no `total`.

**4. Âncora do `lag`.** Todo SQL puxa também a última amostra ANTES da janela (lookback de 1 dia).
Sem isso o primeiro bucket de cada janela perde o delta.

**6. A curva é regressão, não interpolação.** `fit.py` faz OLS (resíduo **vertical**) por trecho de
subida/descida/platô; a suavização serve só para ACHAR os limites dos trechos — o ajuste usa os
pontos **crus**. Grau por **AICc** (tolerância de R² aceitava reta em rampa curva). Nas janelas de
blend entre trechos a linha é combinação linear de dois polinômios — ali ela não é, por definição,
o mínimo-quadrado de nenhum dos dois. **Não trocar por spline/orthogonal fit sem pedido**: a
equação por trecho é o entregável.

**7. Descarte por resíduo é UMA regra só** (`fit.fit`): `|y − p(t)| > max(3·σ_res, 5 % da
amplitude)`, ≤20 % do trecho, com refit sem os descartados. Vale para a REGRESSÃO e para a ESCALA;
a **média entre dias usa TODOS os pontos** (é média dos dados, não do ajuste). **Não criar um
segundo critério de outlier no front.**

## Front do Analytics (`www/analytics.js`)

> Desde 2026-12-17 estas invariantes valem para o `analytics.js` (o painel original, movido sem
> mudança de lógica). O `panel.js` agora é só o invólucro das abas e obedece a H1.

**7b. Toggle é aparência, nunca cálculo.** `Pontos` / `Curva` / `Média` só mostram ou escondem
série. A linha de média desenha **SEMPRE `m.curve`** — já houve o bug de ela cair para `m.points`
quando `Curva` estava desligada, mudando o traçado sem que nenhum dado mudasse.

**8. Eixo Y é TRAVADO, com DOIS regimes.** `ensureY` recalcula só quando muda a chave
`datas|Pontos|entidades` (`state.yKey`):
- com `Pontos`: régua sai dos pontos **MANTIDOS** + média (a curva do dia fica fora — seu envelope
  reintroduziria o descartado);
- sem `Pontos`: sai das **CURVAS** (dias + média), visíveis ou não, com folga `_SLACK` nas duas
  pontas e passo de arredondamento mais fino.

`Curva` / `Média`, **fonte** e **grau** NÃO mexem na régua. `min`/`max` vão **SEMPRE explícitos**
(`null` = automático): o `setOption` faz **merge** e um limite anterior sobreviveria à troca.

**8b. `datesChanged` NÃO chama `build()`.** Passo de data recarrega com debounce de 250 ms; chamar
`build()` antes da resposta calcularia a régua com o payload **VELHO** sob a chave **nova** e ela
ficaria congelada errada. Campo de data vazio = digitação em andamento: não completar com hoje.

**9. Não re-renderizar a árvore dentro do `onchange` do checkbox** — o `<label>` re-dispara o
toggle sobre o input novo e desmarca de volta. A linha atualiza só a própria classe. `syncSynthetic`
obedece a isto: mexe apenas nas duas linhas derivadas do pai, nunca redesenha a árvore.

**9b. A raiz `home` é derivada, não medida.** `Total consumed` sai das 5 fontes
(`series._home_grid`), com a mesma conta do HA — incluindo tirar a parcela **rede → bateria** do
consumo. Os `max(0, …)` são não-lineares e o HA os avalia **por hora**; aqui vão no **bucket do
painel**, então `statistics (1 h)` bate exato com o painel de Energia e as fontes de 5 min podem
divergir (`Σ max(0, x₅) ≥ max(0, Σ xₕ)`). **Isso é decisão, não bug** — não "consertar" clampando
por hora sem falar com o usuário. Os filhos da raiz são os devices de **topo**, e é isso que faz o
`(untracked)` dela ser o `Untracked consumption` do HA sem caso especial.

**10. `Σ filhos` / `(untracked)` são presas ao pai.** Só selecionáveis com o pai selecionado;
desmarcar o pai **desmarca e trava** as duas. A trava é aplicada em três lugares e os três têm que
concordar: `renderTree` (ao desenhar), `syncSynthetic` (ao clicar no pai) e a restauração do estado
salvo (derivada sem o pai na lista é descartada). O id delas **não é `entity_id`** — é
`sum:<pai>` / `untracked:<pai>`; qualquer código que assuma `entity_id` aqui quebra.

**11. O estado salvo não guarda datas.** Só a **distância em dias** (`span = daysBetween() − 1`).
Ao abrir, `Até` = hoje e `De` = hoje − `span`, preso a `MIN_DATE` e ao teto `max_days`. Salvar a
data absoluta faria o painel abrir no passado e parecer congelado.

## HA (integração e painel)

**H1. `set hass(hass)` só GUARDA a referência.** Ele dispara a cada mudança de estado do HA
(dezenas por segundo nesta casa). Qualquer `build()` / `callWS` ali derruba o painel.

**H2. Nada de I/O bloqueante no event loop.** Sem `open()`, `json.load`, `connect()` no import nem
no `async_setup_entry`. O HA 2026.x levanta erro, não warning.

**H3. `async_unload_entry` tem que chamar `frontend.async_remove_panel`.** Sem isso o próximo
setup estoura `ValueError: Overwriting panel`. Estáticos e comandos WS podem ficar — registrá-los
de novo é idempotente (o estático é guardado por flag; ver `architecture.md`).

**H4. Separação de executores.** SQL no executor do **recorder**; `fit` no executor **geral**.
Ver `architecture.md`.

**H5. `max_days` chega como `float`.** O `NumberSelector` devolve `15.0`; sempre `int(...)`, senão
a mensagem de erro sai "60.0". (A entry viva hoje tem `max_days: 15.0`.)

## Planner (2026-12-17)

**P1. `planner_sim.js` é porte numérico do `sim.js` do protótipo.** Os números do plano oficial saem
dele; não "melhorar" a lógica. `R.socMax` ("SOC meta") e `R.socMin` chegam como **FRAÇÃO** (0.95),
internamente viram % — passar 95 vira 9500 % sem erro. SOC mínimo ≥ SOC meta retorna
`{invalid: true, motivo}` e **não simula**; `D.cost === null` zera R$ (`rsC`, `rsB`, `dec`, `fixed`
= `null`) sem lançar. O protótipo deixa a energia acima da meta (recarga a 100 %) ser descarregada
**antes** de `inicio_descarga`; o piso por hora só vale dali em diante — mantido de propósito.
Colunas de `h`: `[rede importada, exportada, solar, carga bat., descarga bat., backup]`.

**P2. Uma instância do `RulesStore`, carregada uma vez, antes das plataformas.** Registrada em
`hass.data` antes de qualquer `await` e carregada sob `asyncio.Lock`; `async_setup_entry` chama
`rules.async_get_rules` antes de `async_forward_entry_setups`. Senão `number` e `switch` correm e
criam dois stores (bug real). Toda escrita de regra passa por `rules.async_aplicar` (valida, grava,
dispara o dispatcher) — nunca mexer em `store.valores` por fora.

**P3. A view recebe `hass` no construtor.** `BillsUploadView(hass)`; nunca `request.app["hass"]`
(AppKey no HA 2026.x). Registrar a view e o serviço uma vez por processo (flags em `hass.data`).

**P4. Conta nunca é sobrescrita, e o nome vem do conteúdo.** Gravação *no-clobber* (`os.link`, senão
`open(..., "xb")`); a referência `AAAA-MM` é lida do **arquivo**, o nome enviado só escolhe o parser
(extensão). Mesmo mês+formato com conteúdo diferente → recusa (409). XML prevalece sobre PDF.
`contas.json` só por `.tmp` + `os.replace` e **nunca** com dado pessoal. Tudo isso no executor
**geral**, sob o lock de `bills_api`.

**P5. A versão mora em dois lugares:** `manifest.json` e `const.VERSION` (cache-busting `?v=`).
`tests/test_const.py` guarda a igualdade; bump é dos dois juntos. Idem `pypdf`: mesma versão exata
em `manifest.json` e no `pyproject.toml`.

**P6. `analytics.js` é cópia fiel do painel antigo** (só o cabeçalho e o `customElements.define`
mudaram). Não editar casualmente; quem mexe segue 7b–11 e H1.

**P7. `planner_data` tem teto próprio** (`PLANNER_MAX_DAYS = 366`), espelhado em `planner.js`; não
usa `max_days` das opções. Período padrão: 365 dias até ontem.
