/* Energy Analytics — aba Planner (custom element `energy-planner-view`).
 *
 * Simula no navegador (planner_sim.js) as regras de carga/descarga da bateria sobre os dados
 * horários reais (`energy_analytics/planner_data`) e mostra o resultado por faixa horária. Texto e
 * estrutura vêm do artifact de referência ("Energia por faixa horária com as regras da bateria"),
 * no tema escuro do painel. Faixas, padrões e passos das regras NÃO estão aqui: vêm de
 * `energy_analytics/planner_rules` (rules.RULES). Aqui ficam só rótulos e explicações.
 *
 * H1: `set hass` só guarda a referência. Nenhum callWS/render fora dos eventos da própria tela (o card
 * "Agora" lê `hass.states` por um timer próprio e, sem amostras, pede o histórico recente da rede).
 * Não usa ECharts (tabelas bastam).
 */
// Mesma query (?v=...) deste módulo vai no planner_sim.js (import estático não carregaria a query).
const Q = new URL(import.meta.url).search;
const {simulate, BANDS, GROUPS} = await import(new URL('./planner_sim.js' + Q, import.meta.url).href);
const {grupoDaData, celula, meiasHorasSemDado, intervalo, passo, resumoDoPeriodo, seriesSoc, valorEm, suavizar, periodoBase, grupoDoEstimado, faixaEixo, socNaCurva, mesesAte, errosDasContas, creditoAnterior, valoresAgora, casaPareada, AGORA} = await import(new URL('./planner_day.js' + Q, import.meta.url).href);

const DAY = 864e5;
const YEAR = 365;
// Espelho de PLANNER_MAX_DAYS (const.py): manter igual. O Planner NÃO usa o `max_days` das opções.
const PLANNER_MAX_DAYS = 366;
const MIN_DATE_FALLBACK = '2024-01-01';
const CONTAS_DESDE = '2015-01';          // 1ª linha da aba Contas EDP
const HOJE_MS = 5 * 60 * 1000;            // o recorder fecha uma linha nova a cada 5 min
const AGORA_MS = 2000;                    // card "Agora": relê hass.states
const HIST_MS = 90 * 1000;                // histórico da rede pedido quando a casa está sem valor
const HIST_INTERVALO_MS = 10 * 1000;      // no máximo um pedido desses a cada tanto
const FAIXA_TR = ['', '', '', 'i', 'p', 'i', ''];   // destaque intermediário/ponta por faixa
const MODOS = [['dia', 'Dia'], ['mes', 'Mês'], ['ano', 'Ano']];
// curvas de SOC (validadas para o fundo escuro): estimado claro ao fundo, real por cima
const COR = {est: '#d28e05', real: '#338ced', eixo: '#9b9b9b', grade: '#2a2a2a', caixa: '#242424', texto: '#e1e1e1',
             alto: '#e57373', medio: '#ffd54f', baixo: '#81c784',   // as cores dos grupos nas tabelas
             gridEst: '#ffffff', gridReal: '#e052c4'};          // cores só do grid

/* Aba Contas EDP: [campo do contas.json, título]. A ordem é a da conta: saldo, injetado e consumido
 * entram; o compensado sai do consumido (sobra o cobrado) e dos créditos (sobra o novo crédito).
 * `ha:` = o medido pelo HA no mesmo período (`bills_ha`). */
// payback descontado pelo IPCA (`roi`), depois do PDF: [grupo, classe, [[título, valor(linha), formato]]]
// fração do investimento, corrigido pela inflação, que a economia já cobriu
const pago = (falta, corrigido) => (corrigido > 0 ? 100 * (1 - falta / corrigido) : null);
const porSistema = s => [
  ['Inv. IPCA', l => l[s].corrigido, 'rs'],
  ['% pago', l => pago(l[s].falta, l[s].corrigido), 'pct'], ['Previsão', l => l[s], 'data'], ['Prazo', () => s, 'prazo']];
const GRUPOS_ROI = [
  ['Consumo', 'sis', [['Total kWh', l => l.casa_kwh, 'fluxo'], ['Total R$', l => l.sem_fv, 'fluxo']]],   // a conta sem o sistema
  ['Economia (R$)', 'eco', [['Economia', l => l.economia, 'fluxo'], ['Acumulada', l => l.acumulada, 'rs'],
    ['Acum. IPCA', l => l.acumulada_ipca, 'rs']]],
  ['Geração', 'ger', porSistema('geracao')],
  ['Armazenamento', 'arm', porSistema('armazenamento').slice(0, -2)],   // previsão e prazo dele são os do total
  ['Total', 'sis', [['% pago', l => pago(l.geracao.falta + l.armazenamento.falta, l.geracao.corrigido + l.armazenamento.corrigido), 'pct'],
    ['Previsão', l => l.armazenamento, 'data'], ['Prazo', () => 'armazenamento', 'prazo']]],     // a geração é paga antes: o total fecha com o armazenamento
];
const COLUNAS_ROI = GRUPOS_ROI.flatMap(([, cls, cols]) => cols.map(([titulo, f, tipo], i) => ({cls: `${cls}${i ? '' : ' kw'}`, titulo, f, tipo})));
const NOTA_ROI = '<b>Consumo · Total kWh</b>: o que a casa consumiu no período (rede + geração + descarga − carga − injetado); <b>Total R$</b>: a conta que viria sem o sistema, na tarifa do mês. ' +
  '<b>Payback descontado pela inflação</b>: o investimento (<b>Inv.</b>) e a economia (<b>Acum. IPCA</b>) são corrigidos pelo IPCA mês a mês; ' +
  '<b>% pago</b>: parte do investimento corrigido já coberta. A economia paga primeiro a geração e depois o armazenamento. Na linha de totais, as colunas de posição mostram o último mês. ' +
  '<b>*</b>: IPCA do mês ainda não publicado; usa a média dos 12 últimos e se ajusta sozinho quando sair. ' +
  '<b>Prazo</b>: do investimento até o % pago chegar a 100 (a = anos, m = meses). <b>Previsão</b>: usa a economia e o IPCA médios dos 12 meses até cada linha; é estimativa, sem troca de bateria nem perda de rendimento.';
// '6a+3m' entre dois meses 'AAAA-MM'
const prazo = (de, ate) => {
  const m = (ate.slice(0, 4) - de.slice(0, 4)) * 12 + (ate.slice(5) - de.slice(5));
  return `${Math.floor(m / 12)}a+${m % 12}m`;
};
const mmaaaa = r => `${r.slice(5)}/${r.slice(0, 4)}`;
const EDP_DO_HA = {injecao: 'injetado_mes_kwh', consumo: 'consumo_kwh'};   // o que a conta diz do mesmo
const COLUNAS_KWH = [
  ['saldo_anterior_kwh', 'saldo'], ['injetado_mes_kwh', 'injetado'], ['ha:injecao', 'Inj-HA'], ['dif:injecao', 'Dif-Inj'], ['creditos_usados_kwh', 'Usado'], ['consumo_kwh', 'Grid'],
  ['ha:consumo', 'Grid-HA'], ['dif:consumo', 'Dif-Grid'],
  ['compensado_kwh', 'compensado'], ['faturado_kwh', 'cobrado'], ['saldo_creditos_kwh', 'crédito'],
];

/* ---------- textos das regras (cópia do SPEC do artifact; "SOC meta", nunca "SOC máximo") ---- */
const SPEC = [
  ['hd', 'Bateria'],
  ['rule', 'capacidade', 'Capacidade', 'Dois módulos LUNA2000 de 5 kWh.'],
  ['rule', 'soc_meta', 'SOC meta (recarga solar)', 'Carga mínima que o solar deve garantir todo dia. Não é limite: acima dela a bateria ainda carrega até 100%, conforme a regra abaixo.'],
  ['txt', 'Depois de atingir a meta', 'O solar segue esta ordem: (a) atender a casa, reduzindo ao máximo o uso da rede; (b) carregar a bateria da meta até 100%; (c) com a casa atendida e a bateria em 100%, injetar o excedente na rede. A faixa acima da meta funciona como pulmão: cobre faltas da casa a qualquer hora, sem descer abaixo da meta.'],
  ['rule', 'soc_minimo', 'SOC mínimo', 'Menor carga permitida, atingida só ao nascer do sol e só quando a previsão garante a recarga.'],
  ['rule', 'eficiencia_bateria', 'Eficiência da bateria (ida e volta)', 'Medida em 2026.'],
  ['rule', 'eficiencia_inversor', 'Eficiência do inversor (CC → CA)', 'Medida em 2026, vale para o solar e para a bateria.'],
  ['rule', 'potencia_maxima', 'Potência máxima de carga e de descarga', ''],
  ['hd', 'Descarga noturna'],
  ['rule', 'inicio_descarga', 'Descarga permitida a partir das', 'Até lá a bateria não desce abaixo do SOC meta (só usa o pulmão acima dele). A partir daí, o piso de cada hora é o SOC da manhã somado ao consumo médio esperado até o nascer do sol (média horária do mês). Assim a bateria fica carregada o máximo possível à noite e só chega ao mínimo perto do nascer do sol.'],
  ['txt', 'SOC da manhã', 'O maior entre o SOC mínimo e (SOC meta − recarga prevista). A recarga prevista é toda a geração solar prevista para o dia, dividida pela folga: até a meta, a bateria tem prioridade sobre a casa. A bateria só termina o dia abaixo da meta se a geração real não bastar.'],
  ['hd', 'Previsão de geração (Solcast)'],
  ['rule', 'p10_noite', 'Peso do P10 na descarga noturna', 'Previsão usada às 18h para definir o SOC da manhã. O restante vem da previsão média (P50). A decisão não pode ser corrigida depois, por isso é mais conservadora.'],
  ['rule', 'folga_noite', 'Folga na descarga noturna', 'A geração prevista é dividida por (1 + folga).'],
  ['rule', 'p10_dia', 'Peso do P10 durante o dia', 'Previsão usada a cada hora para dividir o solar entre a casa e a bateria. Pode ser menos conservadora porque é corrigida pela geração real.'],
  ['rule', 'folga_dia', 'Folga durante o dia', 'A sobra prevista para as horas seguintes é dividida por (1 + folga).'],
  ['rule', 'correcao_geracao_real', 'Corrigir pela geração real do dia', 'Se a geração até o momento ficar abaixo do previsto, o restante do dia é reduzido na mesma proporção.'],
  ['hd', 'Recarga a partir do nascer do sol'],
  ['txt', 'Objetivos, nesta ordem', '(A) chegar ao SOC meta antes do fim da geração solar; (B) usar o mínimo da rede sem comprometer (A).'],
  ['txt', 'Como divide o solar', 'A cada hora compara o que falta carregar com a sobra prevista para as horas seguintes. Com folga, o solar atende primeiro a casa e só o excedente carrega a bateria. Sem folga, a bateria recebe o necessário, ou todo o solar se preciso, e a casa usa a rede. No meio, recebe só a diferença.'],
  ['hd', 'Custo variável: Tarifa Branca EDP (fator sobre a tarifa convencional)'],
  ['rule', 'fator_fora_ponta', 'Fora de ponta', 'Madrugada, manhã, tarde e 21:30 – 00:00 nos dias úteis; o dia todo em fins de semana e feriados.'],
  ['rule', 'fator_intermediario', 'Intermediário', '16:30 – 17:30 e 20:30 – 21:30, dias úteis.'],
  ['rule', 'fator_ponta', 'Ponta', '17:30 – 20:30, dias úteis.'],
  ['rule', 'fator_credito', 'Crédito do kWh injetado', 'Na tarifa convencional o crédito sai de cada fatura (cerca de 0,78).'],
];
const LABEL = Object.fromEntries(SPEC.filter(r => r[0] === 'rule').map(r => [r[1], r[2]]));
const UNIT_TXT = {'%': '%', 'kWh': 'kWh', 'kW': 'kW', 'h': 'h'};

const STYLE = `
  :host{
    --bg:#111; --card:#1c1c1c; --card2:#242424; --divider:#2a2a2a; --fg:#e1e1e1; --fg-dim:#9b9b9b;
    --accent:#03a9f4; --warn:#ffb74d; --bad:#ff8a80; --ok:#81c784; --radius:12px;
    display:block; overflow:auto; background:var(--bg); color:var(--fg);
    font-family:Roboto,-apple-system,"Segoe UI",sans-serif; font-size:14px; line-height:1.45;
  }
  *{box-sizing:border-box}
  main{max-width:1500px;margin:0 auto;padding:16px 16px 48px}
  h1{font-size:22px;font-weight:500;margin:4px 0 8px}
  h2{font-size:17px;font-weight:500;margin:28px 0 8px}
  p{margin:6px 0}
  .seal{display:inline-block;margin:4px 0 10px;padding:4px 12px;border-radius:6px;
        background:rgba(3,169,244,.2);border:1px solid var(--accent);color:#7fd4ff;font-size:13px;font-weight:600}
  .card{background:var(--card);border:1px solid var(--divider);border-radius:var(--radius);overflow-x:auto}
  .dim{color:var(--fg-dim)}
  small{color:var(--fg-dim);font-size:11px;margin-left:3px;font-weight:400}
  button{font-family:inherit;font-size:13px;font-weight:600;padding:7px 14px;border-radius:6px;cursor:pointer;
         background:var(--accent);border:1px solid var(--accent);color:#04202e}
  button.sec{background:var(--card2);border-color:var(--divider);color:var(--fg)}
  button:hover:not(:disabled){filter:brightness(1.15)}
  button:disabled{opacity:.4;cursor:default}
  button:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
  input[type=number],input[type=date]{background:var(--card2);color:var(--fg);border:1px solid var(--divider);
        border-radius:6px;padding:5px 8px;font-family:inherit;font-size:14px}
  input[type=number]{width:84px;text-align:right}
  input[type=checkbox]{accent-color:var(--accent);width:16px;height:16px}
  input.bad{border-color:var(--bad)}
  .bar{display:flex;gap:12px;align-items:center;margin:10px 0 0;flex-wrap:wrap}
  .status{font-size:13px;color:var(--fg-dim)}
  .msg{margin:8px 0;padding:8px 12px;border-radius:8px;font-size:13px;border:1px solid var(--divider);background:var(--card)}
  .msg.warn{border-color:var(--warn);color:var(--warn)}
  .msg.bad{border-color:var(--bad);color:var(--bad)}
  .msg.ok{border-color:var(--ok);color:var(--ok)}
  .msg ul{margin:4px 0 0 18px;padding:0}
  label.f{display:inline-flex;align-items:center;gap:6px;color:var(--fg-dim)}
  /* regras */
  .rules table{width:100%;border-collapse:collapse}
  .rules th,.rules td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--divider);vertical-align:top}
  .rules tr.hd th{background:var(--card2);font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--fg-dim)}
  .rules th[scope=row]{font-weight:500;width:300px}
  .rules td.v{white-space:nowrap;width:150px}
  .rules td.v span{color:var(--fg-dim);margin-left:4px}
  .rules td.d{color:var(--fg-dim);font-size:13px}
  .rules tr.chg th,.rules tr.chg td.v{box-shadow:inset 3px 0 0 var(--warn)}
  .rules .rerr{display:block;color:var(--bad);font-size:12px;margin-top:3px;white-space:normal}
  /* tabela principal */
  table.main{border-collapse:collapse;width:100%;min-width:1180px}
  .main th,.main td{padding:7px 6px;font-size:13px;text-align:right;border-bottom:1px solid var(--divider);white-space:nowrap}
  .main th.band{text-align:left;position:sticky;left:0;background:var(--card);z-index:1;min-width:150px}
  .main th.band b{display:inline-block;width:1.4em;color:var(--accent)}
  .main th.band span{color:var(--fg-dim);font-weight:400;font-size:12px}
  .main th.grp{font-size:14px;text-align:center}
  .main th.grp span{font-weight:400;color:var(--fg-dim);font-size:12px}
  .main .alto{background:rgba(229,115,115,.10)} .main th.alto{background:rgba(229,115,115,.24)}
  .main .medio{background:rgba(255,213,79,.08)} .main th.medio{background:rgba(255,213,79,.20)}
  .main .baixo{background:rgba(129,199,132,.08)} .main th.baixo{background:rgba(129,199,132,.20)}
  .main td.grid,.main th.grid{border-left:2px solid var(--bg)}
  .main td.soc,.main th.soc{border-left:1px solid var(--divider)}
  .main td.z{color:var(--fg-dim)}
  /* faixas intermediária (d, f) e ponta (e): fundo translúcido só na coluna da faixa, sobre o --card
     opaco (a coluna é sticky e o que rola por baixo não pode aparecer) */
  .main tr.i th.band{background:linear-gradient(rgba(255,223,92,.18),rgba(255,223,92,.18)),var(--card)}
  .main tr.p th.band{background:linear-gradient(rgba(247,154,147,.22),rgba(247,154,147,.22)),var(--card)}
  .main tr.tot td,.main tr.tot th{font-weight:700;border-top:2px solid var(--divider)}
  .main tr.money td,.main tr.year td{text-align:left;white-space:normal}
  .main tr.money td span,.main tr.year td span{color:var(--fg-dim)}
  table.main.acomp{min-width:980px}
  .acomp th.band{min-width:170px}
  .acomp th.band em{font-style:normal;color:var(--fg-dim);font-size:11px;margin-left:6px}
  select{background:var(--card2);color:var(--fg);border:1px solid var(--divider);border-radius:6px;padding:6px 8px;font:inherit}
  .bar [hidden]{display:none}
  .seg{display:inline-flex}
  .seg button{background:var(--card2);border-color:var(--divider);color:var(--fg);border-radius:0;margin-left:-1px}
  .seg button:first-child{border-radius:6px 0 0 6px;margin-left:0}
  .seg button:last-child{border-radius:0 6px 6px 0}
  .seg button[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:#04202e}
  #socChart{height:340px;width:100%}
  /* card dos valores ao vivo */
  .agora{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:16px;padding:14px 16px}
  .agora span{display:block;color:var(--fg-dim);font-size:12px}
  .agora b{font-size:24px;font-weight:500;white-space:nowrap}
  .agora b small{font-size:13px;margin-left:6px}
  label.opt{display:inline-flex;align-items:center;gap:8px;margin:0 0 8px;cursor:pointer}
  .leg{display:flex;gap:18px;margin:8px 0;color:var(--fg-dim);font-size:12px}
  .leg i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px;border:1px solid var(--divider)}
  .kyear{font-size:15px;margin:12px 0}
  .kyear b{white-space:nowrap}
  .note{color:var(--fg-dim);font-size:13px}
  .note b{color:var(--fg)}
  /* contas */
  table.bills{border-collapse:collapse;width:100%}
  .bills th,.bills td{padding:7px 12px;text-align:left;border-bottom:1px solid var(--divider);font-size:13px;vertical-align:top}
  .bills th{color:var(--fg-dim);font-weight:500;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
  .bills td.n,.bills th.n{text-align:right;white-space:nowrap}
  .bills th.c{text-align:center}
  .bills .kw{border-left:1px solid var(--divider)}
  .billsBox{overflow-x:auto}
  .bills td:nth-child(1),.bills td:nth-child(2),.bills button{white-space:nowrap}
  .bills th.n{white-space:nowrap}
  .bills .calc{color:var(--fg-dim);font-style:italic}
  .bills tr.tot td{font-weight:700} .bills tr.tot td,.bills tr.ano td{border-bottom:3px solid var(--fg-dim)}
  .bills .ha{color:#5fd4c4;background:rgba(95,212,196,.09)}
  .bills .eha{background:rgba(95,212,196,.09)} .bills th.eha{color:#ce93d8}
  .bills .tag.eha{color:#ce93d8;border-color:#ce93d8} .bills td.eha{color:#ce93d8}
  .bills .tag.eha.pos{color:#5fd4c4;border-color:#5fd4c4} .bills td.eha.pos{color:#5fd4c4}   /* positivo: cor do Inj-HA */
  .bills .eco{background:rgba(224,176,80,.09)} .bills th.eco{color:#e0b050}
  .bills .ger{background:rgba(139,195,74,.09)} .bills th.ger{color:#8bc34a}
  .bills .arm{background:rgba(100,181,246,.09)} .bills th.arm{color:#64b5f6}
  .bills .sis{background:rgba(255,138,101,.11)} .bills th.sis{color:#ff8a65}
  .bills td.eco,.bills td.ger,.bills td.arm,.bills td.sis{text-align:right;white-space:nowrap}
  .bills th,.bills td{padding-left:9px;padding-right:9px}
  .tag{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;border:1px solid var(--divider)}
  .tag.ok{color:var(--ok);border-color:var(--ok)} .tag.chk{color:var(--warn);border-color:var(--warn)}
  /* diálogo */
  .ov{position:fixed;inset:0;background:rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center;z-index:10}
  .ov[hidden]{display:none}
  .dlg{background:var(--card);border:1px solid var(--divider);border-radius:var(--radius);padding:20px;
       width:min(560px,92vw);max-height:86vh;overflow:auto}
  .dlg h3{margin:0 0 10px;font-size:17px;font-weight:500}
  .dlg ul{margin:8px 0 12px;padding:0;list-style:none}
  .dlg li{padding:5px 0;border-bottom:1px solid var(--divider);display:flex;justify-content:space-between;gap:12px}
  .dlg li span{white-space:nowrap}
  .dlg .acts{display:flex;justify-content:flex-end;gap:10px;margin-top:14px}
`;

const TEMPLATE = `
<main>
<section id="pageAcomp">
  <h1>Acompanhamento</h1>
  <p class="dim">Em cada célula, o valor <b>real</b> e, entre parênteses, o <b>estimado</b> (a média por dia da tabela Estatística, no grupo do mês de cada dia). No dia, kWh do dia; no mês e no ano, a <b>média por dia</b>. Até 31/12/2026 a base do estimado são os últimos 365 dias; de 2027 em diante, o ano de 2026. <b>SOC mín</b> e <b>SOC final</b> são o menor e o último SOC da faixa (na faixa em andamento, o atual). <b>Autonomia média</b> parte do SOC médio no início da faixa; <b>autonomia final</b> parte do SOC final no fim da faixa (na faixa em andamento, agora).</p>
  <div class="bar" style="margin:0 0 8px">
    <button type="button" id="prevDay" class="sec" title="anterior" aria-label="anterior">◀</button>
    <label class="f" id="pickDay">Data <input type="date" id="day"></label>
    <label class="f" id="pickMonth" hidden>Mês <select id="month"></select></label>
    <label class="f" id="pickYear" hidden>Ano <select id="year"></select></label>
    <button type="button" id="nextDay" class="sec" title="seguinte" aria-label="seguinte">▶</button>
    <span class="seg" role="group" aria-label="agrupamento" id="modos">${MODOS.map(([k, t]) => `<button type="button" data-modo="${k}" aria-pressed="${k === 'dia'}">${t}</button>`).join('')}</span>
    <button type="button" id="todayBtn" class="sec">Hoje</button>
    <span class="status" id="todayInfo" role="status"></span>
  </div>
  <div id="todayMsg"></div>
  <h2 id="socTitle">SOC da bateria</h2>
  <p class="dim" id="socNote"></p>
  <label class="opt"><input type="checkbox" id="verGrid"> Mostrar grid (kWh por hora, eixo à direita)</label>
  <div class="card"><div id="socChart" role="img" aria-label="Gráfico do SOC real e estimado, com o grid opcional"></div></div>
  <div class="card" style="margin-top:12px"><table class="main acomp" id="today"></table></div>
  <div class="leg"><span><i style="background:transparent"></i>Fora de ponta</span><span><i style="background:#ffdf5c"></i>Intermediário (d, f)</span><span><i style="background:#f79a93"></i>Ponta (e)</span></div>
  <h2>Agora</h2>
  <p class="dim">Valores ao vivo, qualquer que seja a data escolhida acima. <b>Casa</b> é a saída do inversor mais o que vem da rede (ou menos o que vai para ela), atrasa cerca de 15 s; num salto grande da rede, até 35 s, esperando o inversor.</p>
  <div class="card agora" id="agora"></div>
</section>
<section id="pagePlanner" hidden>
  <h1>Energia por faixa horária com as regras da bateria</h1>
  <div class="seal" id="seal">Planejamento oficial</div>
  <p id="intro" class="dim">Dados reais do período, refeitos como se a bateria tivesse seguido as regras abaixo. Mude qualquer valor e todas as tabelas são recalculadas.</p>

  <h2>Regras</h2>
  <div class="card rules"><table><tbody id="rules"></tbody></table></div>
  <div id="ruleMsg"></div>
  <div class="bar">
    <button type="button" id="apply" disabled>Aplicar às regras</button>
    <button type="button" id="discard" class="sec" disabled>Descartar edições</button>
    <span class="status" id="status" role="status"></span>
  </div>

  <h2>Período</h2>
  <div class="bar" style="margin-top:0">
    <label class="f">De <input type="date" id="from"></label>
    <label class="f">Até <input type="date" id="to"></label>
    <span class="status" id="periodInfo"></span>
  </div>
  <div id="loadMsg"></div>

  <h2>Estatística</h2>
  <p class="dim">Somas em kWh no período e, entre parênteses, a média por dia. <b>SOC</b> é a carga média da bateria na faixa; <b>autonomia</b> é quanto tempo ela sustentaria os circuitos de backup se faltasse energia no início da faixa.</p>
  <div class="card"><table class="main" id="main"></table></div>
  <div class="leg"><span><i style="background:transparent"></i>Fora de ponta</span><span><i style="background:#ffdf5c"></i>Intermediário (d, f)</span><span><i style="background:#f79a93"></i>Ponta (e)</span></div>

  <h2>Estimado base anual</h2>
  <div id="money"></div>

  <h2>Notas</h2>
  <div id="notes"></div>
</section>
<section id="pageContas" hidden>
  <h1>Contas da EDP</h1>
  <div class="bar" style="margin-top:0">
    <button type="button" id="upload">Enviar conta</button>
    <button type="button" id="scan" class="sec">Ler contas novas</button>
    <input type="file" id="file" accept=".pdf,.xml,application/pdf,text/xml,application/xml" multiple hidden>
    <span class="status" id="billStatus" role="status"></span>
  </div>
  <div id="billMsg"></div><div id="roiResumo"></div>
  <div class="card billsBox" style="margin-top:8px"><table class="bills" id="bills"></table></div>
  <p class="dim"><b>saldo</b>: créditos que vieram dos meses anteriores; com <b>*</b>, a fatura não o traz e o valor é o crédito do mês anterior. <b>injetado</b>: o que a casa mandou para a rede no mês. <b>Usado</b>: parte do compensado que veio do saldo de meses anteriores. <b>Grid</b>: o que veio da rede, lido no medidor. <b>compensado</b>: kWh abatidos com créditos. <b>cobrado</b>: Grid menos compensado. <b>crédito</b>: o novo saldo (saldo mais injetado menos compensado). Os kWh aparecem sem decimais; "—" é o que a conta não informa. <b>Erro</b>: quanto o valor da conta está acima (+) ou abaixo (−) do esperado. O <b>saldo</b> deve ser o crédito do mês anterior; o <b>cobrado</b>, Grid menos compensado; o <b>crédito</b>, saldo mais injetado menos compensado. Diferença de até 1 kWh é arredondamento e não aparece; fica vazio também quando falta dado para conferir. <b>Inj-HA</b> e <b>Grid-HA</b>: o que o HA mediu na rede no mesmo período; <b>Dif-Inj</b>: injetado − Inj-HA; <b>Dif-Grid</b>: Grid-HA − Grid. Nas duas, (−) é perda para nós em relação à EDP e (+) é ganho; vazio = sem diferença. A conta não traz a hora da leitura: cada dia de leitura é dividido na hora cheia que deixa EDP e HA mais próximos no conjunto dos meses (passe o mouse no valor para ver a hora). <b>!</b> = há dias sem medição no HA no período: o valor e a diferença entram assim mesmo, incompletos. Linha <b>Fotovoltaico</b>: soma de cada coluna a partir da primeira conta com o sistema (o mês do título); saldo e crédito não se somam. Os totais do HA e os de <b>Dif</b> incluem os meses incompletos. <b>Total</b>: o valor da fatura, com impostos e iluminação pública.</p>
  <p class="dim" id="roiNota"></p>
</section>
</main>
<div class="ov" id="ov" hidden>
  <div class="dlg" role="dialog" aria-modal="true" aria-labelledby="dlgT">
    <h3 id="dlgT">Aplicar às regras</h3>
    <p class="dim">Estes valores passam a ser os das entidades de regra do Planner:</p>
    <ul id="dlgList"></ul>
    <div id="dlgErr"></div>
    <div class="acts">
      <button type="button" class="sec" id="dlgNo">Cancelar</button>
      <button type="button" id="dlgYes">Confirmar e aplicar</button>
    </div>
  </div>
</div>
`;

/* ---------- utilidades ----------------------------------------------------------------------- */
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const br = (x, d = 0) => x.toLocaleString('pt-BR', {minimumFractionDigits: d, maximumFractionDigits: d});
const hm = h => { if (h >= 48) return '48h+'; const t = Math.round(h * 6) * 10; return Math.floor(t / 60) + 'h' + String(t % 60).padStart(2, '0'); };
const iso = d => d.toISOString().slice(0, 10);
const addDays = (s, n) => iso(new Date(new Date(s + 'T12:00:00Z').getTime() + n * DAY));
const daysBetween = (a, b) => Math.round((new Date(b + 'T12:00:00Z') - new Date(a + 'T12:00:00Z')) / DAY) + 1;
const dmy = s => (s && s.length >= 10) ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` : '—';
const dm = s => dmy(s).slice(0, 5);       // sem o ano: a referência já o diz ('—' continua '—')
const brl = x => 'R$ ' + br(x, 2);
const okDate = s => /^\d{4}-\d{2}-\d{2}$/.test(s || '');

class EnergyPlannerView extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: 'open'});
    this._booted = false;
    this._tabela = [];           // [{key,kind,default,min,max,step,unit}] de planner_rules
    this._spec = {};             // key -> linha da tabela
    this.A = {};                 // valores aplicados (do HA)
    this.V = {};                 // valores em edição
    this.aplicadoEm = null;
    this.D = null;               // payload de planner_data
    this.R = null;               // resultado do simulate() em tela
    this.T = null;               // {today, days, modo, ancora} de planner_days
    this._seqDia = 0; this._diaTimer = null; this._dtDia = null;
    this.day = null;             // data escolhida no Acompanhamento; null = hoje (acompanha a virada)
    this.modo = 'dia';           // agrupamento do Acompanhamento: dia | mes | ano
    this._casa = casaPareada(); this._casaAgora = null; this._histEm = 0;   // card "Agora"
    this.verGrid = false; this._socSeries = null;  // linhas do grid no gráfico: desligadas ao abrir
    this.Db = null; this._rb = null;   // base fixa (2027 em diante): dados e simulação em cache
    this._chart = null; this._echarts = null; this._ro = null; this._socOpt = null;
    this._page = 'acomp'; this._scroll = {};
    this._loadErr = null; this._pronto = false;
    this.bills = []; this.ha = {}; this.roi = null;
    this.meta = {min_date: MIN_DATE_FALLBACK, today: null};
    this.from = ''; this.to = '';
    this._seq = 0;               // descarta resposta velha de planner_data
    this._runTimer = null; this._dtTimer = null;
  }

  // H1: só guarda. Nada de render nem de callWS aqui.
  set hass(hass) { this._hass = hass; }
  get hass() { return this._hass; }
  set narrow(v) { this.toggleAttribute('narrow', !!v); }

  // Acompanhamento, Planner e Contas EDP são o mesmo elemento: o estimado segue o período e as regras.
  set page(p) {
    if (p === this._page) { if (this._booted && p === 'acomp' && this._pronto) this._loadDay(); return; }
    this._scroll[this._page] = this.scrollTop;
    this._page = p;
    if (!this._booted) return;
    this._applyPage();
    if (p === 'contas' && this._booted && this._pronto) this._loadBills();   // pode ter chegado conta nova
    if (p === 'acomp' && this._pronto) this._loadDay();
  }
  get page() { return this._page; }

  _applyPage() {
    this.$('pageAcomp').hidden = this._page !== 'acomp';
    this.$('pagePlanner').hidden = this._page !== 'planner';
    this.$('pageContas').hidden = this._page !== 'contas';
    this.scrollTop = this._scroll[this._page] || 0;
    this._renderAgora();
  }

  connectedCallback() {
    if (this._booted) return;
    this._booted = true;
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>${TEMPLATE}`;
    this._wire();
    this._init();
    this._applyPage();
    this._diaTimer = setInterval(() => {
      // o ano não se recarrega sozinho: é muita linha para mudar quase nada
      if (!document.hidden && !this.hidden && this._page === 'acomp' && !this.day && this.modo !== 'ano') this._loadDay();
      if (!document.hidden && !this.hidden && this._page === 'contas' && this._pronto) this._loadBills();
    }, HOJE_MS);
    // a casa precisa do histórico curto da rede: amostra sempre, desenha só com a tela visível
    this._agoraTimer = setInterval(() => this._tickAgora(), AGORA_MS);
    this._tickAgora();
  }

  disconnectedCallback() {
    clearTimeout(this._runTimer); clearTimeout(this._dtTimer); clearTimeout(this._dtDia); clearInterval(this._diaTimer); clearInterval(this._agoraTimer);
    if (this._ro) { this._ro.disconnect(); this._ro = null; }
    if (this._chart) { this._chart.dispose(); this._chart = null; }
    this._booted = false;
  }

  $(id) { return this.shadowRoot.getElementById(id); }
  get _admin() { return !!(this._hass && this._hass.user && this._hass.user.is_admin); }
  _ws(type, extra) { return this._hass.callWS({type: 'energy_analytics/' + type, ...(extra || {})}); }

  static _erros(err) {
    const l = err && ((err.error && err.error.erros) || err.erros);
    if (Array.isArray(l) && l.length) return l;
    return [(err && (err.message || (err.error && err.error.message))) || String(err || 'erro desconhecido')];
  }

  /* ---------- card "Agora" ------------------------------------------------------------------- */
  _tickAgora() {
    this._casaAgora = this._casa(this._hass && this._hass.states, Date.now());
    if (document.hidden || this.hidden) return;
    this._renderAgora();
    if (this._casaAgora === null) this._semearCasa();
  }

  // Sem amostras ainda (tela recém-aberta ou retomada): busca a rede recente no HA.
  async _semearCasa() {
    const rede = this._hass && this._hass.states[AGORA.rede];
    const fim = Date.parse(rede && rede.last_updated);
    if (!Number.isFinite(fim) || Date.now() - this._histEm < HIST_INTERVALO_MS) return;
    this._histEm = Date.now();
    try {
      const r = await this._hass.callWS({type: 'history/history_during_period', start_time: new Date(fim - HIST_MS).toISOString(),
        entity_ids: [AGORA.rede], minimal_response: true, no_attributes: true, significant_changes_only: false});
      this._casa.semear(r && r[AGORA.rede]);
      this._casaAgora = this._casa(this._hass.states, Date.now());
      this._renderAgora();
    } catch (e) { /* sem histórico, a casa aparece quando as amostras do próprio card bastarem */ }
  }

  _renderAgora() {
    const el = this.$('agora');
    if (!el || this._page !== 'acomp') return;
    const v = valoresAgora(this._hass && this._hass.states);
    const kw = w => (w === null ? '—' : `${br(Math.abs(w) / 1000, 2)} kW`);
    const item = (rot, valor, cor, extra = '') => `<div><span>${rot}</span><b${cor ? ` style="color:${cor}"` : ''}>${valor}${extra ? `<small>${extra}</small>` : ''}</b></div>`;
    const cap = this._spec.capacidade ? this.A.capacidade : null;
    const bat = v.bateria === null ? '' : (Math.abs(v.bateria) < 20 ? 'parada' : (v.bateria > 0 ? 'carregando' : 'descarregando'));
    const html = item('SOC da bateria', v.soc === null ? '—' : `${br(v.soc)}%`, '', v.soc === null || !cap ? '' : `${br(v.soc * cap / 100, 1)} kWh`) +
      item('Casa consumindo', kw(this._casaAgora), '', this._casaAgora === null && v.soc !== null ? 'medindo…' : '') +
      item('Exportando para a rede', kw(v.exportando), '#5fd4c4') +
      item('Importando da rede', kw(v.importando), COR.gridReal) +
      item('Geração solar', kw(v.solar), COR.est) +
      item('Bateria', kw(v.bateria), COR.real, bat);
    if (el.innerHTML !== html) el.innerHTML = html;
  }

  /* ---------- eventos ------------------------------------------------------------------------ */
  _wire() {
    this.$('verGrid').addEventListener('change', e => { this.verGrid = e.target.checked; this._drawSoc(this._socSeries); });
    this.$('from').addEventListener('change', () => this._datesChanged());
    this.$('to').addEventListener('change', () => this._datesChanged());
    this.$('apply').addEventListener('click', () => this._openDialog());
    this.$('discard').addEventListener('click', () => this._discard());
    this.$('dlgNo').addEventListener('click', () => { this.$('ov').hidden = true; });
    this.$('dlgYes').addEventListener('click', () => this._applyRules());
    this.$('upload').addEventListener('click', () => this.$('file').click());
    this.$('file').addEventListener('change', () => this._upload());
    this.$('scan').addEventListener('click', () => this._scan());
    this.$('todayBtn').addEventListener('click', () => this._setDay(null));
    this.$('prevDay').addEventListener('click', () => this._stepDay(-1));
    this.$('nextDay').addEventListener('click', () => this._stepDay(1));
    this.$('modos').addEventListener('click', e => {
      const b = e.target.closest('button[data-modo]');
      if (b) this._setModo(b.dataset.modo);
    });
    this.$('month').addEventListener('change', () => this._setDay(this.$('month').value + '-01'));
    this.$('year').addEventListener('change', () => this._setDay(this.$('year').value + '-01-01'));
    this.$('day').addEventListener('change', () => {
      const v = this.$('day').value;
      if (!okDate(v) || v < this.meta.min_date) return;   // campo vazio ou ano incompleto = digitando
      clearTimeout(this._dtDia);
      this._dtDia = setTimeout(() => this._setDay(v), 250);
    });
    this.$('bills').addEventListener('click', e => {
      const b = e.target.closest('button[data-ref]');
      if (b) this._confirmBill(b.dataset.ref, b);
      const v = e.target.closest('button[data-pdf]');
      if (v) this._openPdf(v.dataset.pdf);
    });
  }

  async _init() {
    this.$('status').textContent = 'Carregando…';
    try {
      const [rules, meta] = await Promise.all([
        this._ws('planner_rules'),
        this._ws('tree').catch(() => null),   // só para min_date/today; o Planner não usa a árvore
      ]);
      this._tabela = rules.tabela || [];
      this._spec = Object.fromEntries(this._tabela.map(r => [r.key, r]));
      this.A = {};
      for (const r of this._tabela) this.A[r.key] = (rules.valores && r.key in rules.valores) ? rules.valores[r.key] : r.default;
      this.V = {...this.A};
      this.aplicadoEm = rules.aplicado_em || null;
      if (meta) this.meta = {min_date: meta.min_date || MIN_DATE_FALLBACK, today: meta.today || null};
    } catch (err) {
      this.$('status').textContent = '';
      this.$('ruleMsg').innerHTML = `<div class="msg bad">Não foi possível ler as regras: ${esc(EnergyPlannerView._erros(err).join('; '))}</div>`;
      this.$('todayMsg').innerHTML = this.$('ruleMsg').innerHTML;
      return;
    }
    this._renderSeal();
    this._renderRules();
    this._initPeriod();
    this._refreshRuleState();
    this.$('status').textContent = '';
    this._loadBills();
    this._loadData();
    this._pronto = true;
    this._loadDay();
  }

  /* ---------- selo e regras ------------------------------------------------------------------ */
  _renderSeal() {
    const d = this.aplicadoEm ? new Date(this.aplicadoEm) : null;
    const txt = d && !isNaN(d) ? `versão de ${d.toLocaleDateString('pt-BR')}` : 'regras padrão, ainda não aplicadas';
    this.$('seal').textContent = `Planejamento oficial · ${txt} · base para as automações do Home Assistant`;
  }

  _fmt(key, v) {
    const s = this._spec[key];
    if (typeof v === 'boolean') return v ? 'ligado' : 'desligado';
    const dec = s && s.step && s.step < 0.01 ? 3 : (s && s.step && s.step < 1 ? 1 : 0);
    const u = s && s.unit ? (UNIT_TXT[s.unit] || s.unit) : '';
    const n = Number.isFinite(v) ? br(v, dec) : '—';
    return u === '%' ? `${n} %` : (u ? `${n} ${u}` : n);
  }

  _renderRules() {
    const rows = SPEC.map(r => {
      if (r[0] === 'hd') return `<tr class="hd"><th colspan="3" scope="colgroup">${esc(r[1])}</th></tr>`;
      if (r[0] === 'txt') return `<tr><th scope="row">${esc(r[1])}</th><td class="d" colspan="2">${esc(r[2])}</td></tr>`;
      const [, key, label, desc] = r;
      const s = this._spec[key];
      if (!s) return '';   // regra do texto que o backend não conhece: não inventar faixa
      const v = this.V[key];
      const inp = s.kind === 'switch'
        ? `<input type="checkbox" id="r_${key}" data-k="${key}" ${v ? 'checked' : ''}>`
        : `<input type="number" id="r_${key}" data-k="${key}" min="${s.min}" max="${s.max}" step="${s.step}" value="${v}">`;
      const un = s.kind === 'switch' ? '' : (s.unit ? esc(s.unit) : (key === 'fator_credito' || key.startsWith('fator_') ? '×' : ''));
      return `<tr data-row="${key}"><th scope="row"><label for="r_${key}">${esc(label)}</label></th>` +
        `<td class="v">${inp}<span>${un}</span><span class="rerr" id="e_${key}"></span></td><td class="d">${esc(desc)}</td></tr>`;
    }).join('');
    this.$('rules').innerHTML = rows;
    this.$('rules').addEventListener('input', e => this._onEdit(e));
    this.$('rules').addEventListener('change', e => { if (e.target.type === 'checkbox') this._onEdit(e); });
  }

  _onEdit(e) {
    const el = e.target, k = el.dataset && el.dataset.k;
    if (!k) return;
    if (el.type === 'checkbox') this.V[k] = el.checked;
    else {
      const x = parseFloat(el.value);
      if (isNaN(x)) return;              // digitação em andamento: não mexe
      this.V[k] = x;
    }
    this._refreshRuleState();
    this._schedule();
  }

  // Erros de validação NA ORDEM do backend (rules.validar): faixa por campo e SOC mínimo < SOC meta.
  _validate() {
    const campo = {}, geral = [];
    for (const r of this._tabela) {
      if (r.kind !== 'number') continue;
      const v = this.V[r.key];
      if (typeof v !== 'number' || !isFinite(v) || v < r.min || v > r.max) campo[r.key] = `fora da faixa (${String(r.min).replace('.', ',')} a ${String(r.max).replace('.', ',')})`;
    }
    if (this.V.soc_minimo >= this.V.soc_meta) geral.push('O SOC mínimo precisa ficar abaixo do SOC meta.');
    return {campo, geral};
  }

  _dirtyKeys() { return this._tabela.map(r => r.key).filter(k => this.V[k] !== this.A[k]); }

  _refreshRuleState() {
    const dirty = new Set(this._dirtyKeys());
    const val = this._validate();
    this.shadowRoot.querySelectorAll('tr[data-row]').forEach(tr => tr.classList.toggle('chg', dirty.has(tr.dataset.row)));
    this.shadowRoot.querySelectorAll('input[data-k]').forEach(i => i.classList.toggle('bad', !!val.campo[i.dataset.k]));
    this._tabela.forEach(r => { const e = this.$('e_' + r.key); if (e) e.textContent = val.campo[r.key] || ''; });
    if (val.geral.length) { const e = this.$('e_soc_minimo'); if (e) e.textContent = (e.textContent ? e.textContent + '; ' : '') + 'precisa ficar abaixo do SOC meta'; }
    const msgs = [];
    if (val.geral.length) msgs.push(`<div class="msg bad" role="alert">${val.geral.map(esc).join('<br>')} A simulação fica parada até corrigir.</div>`);
    if (Object.keys(val.campo).length) msgs.push('<div class="msg bad" role="alert">Há valores fora da faixa permitida (marcados acima).</div>');
    if (dirty.size) msgs.push(`<div class="msg warn">Há ${dirty.size} edição(ões) ainda não aplicada(s): o que está na tela é uma simulação, não as regras oficiais.</div>`);
    this.$('ruleMsg').innerHTML = msgs.join('');
    const bloqueado = val.geral.length > 0 || Object.keys(val.campo).length > 0;
    this.$('apply').disabled = !dirty.size || bloqueado || !this._admin || this._applying;
    this.$('apply').title = !this._admin ? 'Só administradores podem aplicar' : '';
    this.$('discard').disabled = !dirty.size;
    return val;
  }

  _discard() {
    this.V = {...this.A};
    this.shadowRoot.querySelectorAll('input[data-k]').forEach(i => {
      const v = this.V[i.dataset.k];
      if (i.type === 'checkbox') i.checked = !!v; else i.value = v;
    });
    this._refreshRuleState();
    this._schedule();
  }

  // Aplicar: lista cada mudança de → para e só depois chama planner_apply (só as chaves alteradas; o backend aceita parcial).
  _openDialog() {
    const keys = this._dirtyKeys();
    if (!keys.length) return;
    this.$('dlgList').innerHTML = keys.map(k =>
      `<li><b>${esc(LABEL[k] || k)}</b><span>${esc(this._fmt(k, this.A[k]))} → <b>${esc(this._fmt(k, this.V[k]))}</b></span></li>`).join('');
    this.$('dlgErr').innerHTML = '';
    this.$('dlgYes').disabled = false;
    this.$('ov').hidden = false;
    this.$('dlgYes').focus();
  }

  async _applyRules() {
    this._applying = true;
    this.$('dlgYes').disabled = true;
    this.$('dlgErr').innerHTML = '';
    try {
      const res = await this._ws('planner_apply', {valores: Object.fromEntries(this._dirtyKeys().map(k => [k, this.V[k]]))});
      const vals = res.valores || this.V;
      for (const r of this._tabela) this.A[r.key] = r.key in vals ? vals[r.key] : this.V[r.key];
      this.V = {...this.A};
      this.aplicadoEm = res.aplicado_em || this.aplicadoEm;
      this._renderToday();
      this._renderSeal();
      this.$('ov').hidden = true;
      this.$('status').textContent = 'Regras aplicadas.';
      setTimeout(() => { if (this.$('status').textContent === 'Regras aplicadas.') this.$('status').textContent = ''; }, 4000);
    } catch (err) {
      const l = EnergyPlannerView._erros(err);
      this.$('dlgErr').innerHTML = `<div class="msg bad" role="alert">Não foi possível aplicar:<ul>${l.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>`;
    } finally {
      this._applying = false;
      this.$('dlgYes').disabled = false;
      this._refreshRuleState();
    }
  }

  /* ---------- período ------------------------------------------------------------------------ */
  _initPeriod() {
    const hoje = this.meta.today || iso(new Date());
    const to = addDays(hoje, -1);                       // ontem = último dia completo
    let from = addDays(to, -(YEAR - 1));
    if (from < this.meta.min_date) from = this.meta.min_date;
    const base = periodoBase(hoje);                     // 2027+: o período padrão é a base, parada
    this.from = base ? base.from : from; this.to = base ? base.to : to;
    this.$('from').min = this.$('to').min = this.meta.min_date;
    this.$('from').max = this.$('to').max = to;
    this.$('from').value = this.from; this.$('to').value = this.to;
  }

  // Passo de data só recarrega (debounce 250 ms); NÃO desenha antes da resposta (8b).
  _datesChanged() {
    const f = this.$('from').value, t = this.$('to').value;
    if (!okDate(f) || !okDate(t)) return;               // campo vazio = digitação em andamento
    this.from = f <= t ? f : t; this.to = f <= t ? t : f;
    if (daysBetween(this.from, this.to) > PLANNER_MAX_DAYS) {   // teto do Planner: puxa o De
      this.from = addDays(this.to, -(PLANNER_MAX_DAYS - 1));
      this.$('from').value = this.from;
    }
    clearTimeout(this._dtTimer);
    this._dtTimer = setTimeout(() => this._loadData(), 250);
  }

  async _loadData() {
    const seq = ++this._seq;
    const n = daysBetween(this.from, this.to);
    this.$('periodInfo').textContent = `${n} dia(s)`;
    this.$('loadMsg').innerHTML = '';
    this.$('status').textContent = 'Carregando dados…';
    try {
      const D = await this._ws('planner_data', {from: this.from, to: this.to});
      if (seq !== this._seq) return;                    // chegou resposta de um pedido mais novo
      this.D = D;
      this._loadErr = null;
    } catch (err) {
      if (seq !== this._seq) return;
      this.D = null; this.R = null;
      this._loadErr = EnergyPlannerView._erros(err).join('; ');
      this._renderToday();
      this.$('loadMsg').innerHTML = `<div class="msg bad" role="alert">Não foi possível carregar o período: ${esc(EnergyPlannerView._erros(err).join('; '))}</div>`;
      this.$('status').textContent = '';
      this.$('main').innerHTML = ''; this.$('money').innerHTML = ''; this.$('notes').innerHTML = '';
      return;
    }
    this.$('status').textContent = '';
    this._run();
  }

  get _hoje() { return (this.T && this.T.today) || this.meta.today || iso(new Date()); }

  _stepDay(n) { this._setDay(passo(this.modo, this.day || this._hoje, n)); }

  // Data de referência: null = o período corrente (acompanha a virada do dia).
  _setDay(d) {
    const hoje = this._hoje;
    let v = !d ? null : (d < this.meta.min_date ? this.meta.min_date : d);
    if (v && intervalo(this.modo, v, hoje, this.meta.min_date).fim >= hoje) v = null;
    this.day = v;
    this.$('day').value = v || hoje;
    this.$('todayInfo').textContent = 'Carregando…';
    this._loadDay();
  }

  _setModo(m) {
    if (m === this.modo) return;
    this.modo = m;
    for (const b of this.$('modos').querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.modo === m));
    this.$('pickDay').hidden = m !== 'dia';
    this.$('pickMonth').hidden = m !== 'mes';
    this.$('pickYear').hidden = m !== 'ano';
    this._setDay(this.day);
  }

  async _loadDay() {
    const seq = ++this._seqDia, modo = this.modo, dia = this.day;
    let args = {};
    if (dia || modo !== 'dia') {
      const iv = intervalo(modo, dia || this._hoje, this._hoje, this.meta.min_date);
      args = {from: iv.ini, to: iv.fim};
    }
    try {
      const [res] = await Promise.all([this._ws('planner_days', args), this._carregaBase()]);
      if (seq !== this._seqDia) return;
      this.T = {today: res.today, days: res.days, modo, ancora: dia || res.today};
    } catch (err) {
      if (seq !== this._seqDia) return;
      this.T = null;
      this.$('todayInfo').textContent = '';
      this.$('todayMsg').innerHTML = `<div class="msg bad" role="alert">Não foi possível ler o período: ${esc(EnergyPlannerView._erros(err).join('; '))}</div>`;
      this.$('today').innerHTML = '';
      this._drawSoc(null);
      return;
    }
    this._fillPickers();
    this._renderToday();
  }

  async _carregaBase() {
    const base = periodoBase(this._hoje);
    if (!base || this.Db) return;
    this.Db = await this._ws('planner_data', base);
  }

  // Simulação que dá o estimado do Acompanhamento. Até 2026 é a da tela do Planner; de 2027 em diante
  // é a base fixa com as regras APLICADAS (datas e edições do Planner não mexem nela).
  _ref() {
    if (!periodoBase(this._hoje)) return {r: this.R, fixa: false};
    if (!this.Db || !this.Db.n) return {r: null, fixa: true};
    const regras = this._rulesForSim(this.A), chave = JSON.stringify(regras);
    if (!this._rb || this._rb.chave !== chave || this._rb.D !== this.Db) {
      const r = simulate(this.Db, regras);
      this._rb = {chave, D: this.Db, r: r.invalid ? null : r};
    }
    return {r: this._rb.r, fixa: true};
  }

  _fillPickers() {
    const {today, ancora} = this.T, min = this.meta.min_date;
    const inp = this.$('day');
    inp.min = min; inp.max = today; inp.value = ancora;
    const meses = [], anos = [];
    for (let d = today.slice(0, 7) + '-01'; d.slice(0, 7) >= min.slice(0, 7); d = passo('mes', d, -1)) meses.push(d.slice(0, 7));
    for (let a = Number(today.slice(0, 4)); a >= Number(min.slice(0, 4)); a--) anos.push(String(a));
    this.$('month').innerHTML = meses.map(m => `<option value="${m}">${intervalo('mes', m + '-01', today, min).rotulo}</option>`).join('');
    this.$('year').innerHTML = anos.map(a => `<option value="${a}">${a}</option>`).join('');
    this.$('month').value = ancora.slice(0, 7);
    this.$('year').value = ancora.slice(0, 4);
    const iv = intervalo(this.T.modo, ancora, today, min);
    this.$('nextDay').disabled = iv.fim >= today;
    this.$('prevDay').disabled = iv.ini <= min;
  }

  /* ---------- simulação ---------------------------------------------------------------------- */
  _schedule() {
    clearTimeout(this._runTimer);
    this.$('status').textContent = 'Recalculando…';
    this._runTimer = setTimeout(() => this._run(), 150);
  }

  // Valores da tela -> regras do simulate(): porcentagens viram fração; folgas viram 1 + %/100.
  _rulesForSim(V = this.V) {
    const c = (k) => {
      const s = this._spec[k];
      return Math.min(s.max, Math.max(s.min, V[k]));     // só para simular; o campo fora da faixa já foi marcado
    };
    return {
      cap: c('capacidade'), socMax: c('soc_meta') / 100, socMin: c('soc_minimo') / 100,
      etaBat: c('eficiencia_bateria') / 100, etaInv: c('eficiencia_inversor') / 100,
      pmax: c('potencia_maxima'), dStart: c('inicio_descarga'),
      wP10: c('p10_noite') / 100, folga: 1 + c('folga_noite') / 100,
      wDay: c('p10_dia') / 100, fDay: 1 + c('folga_dia') / 100, corr: !!V.correcao_geracao_real,
      tar: {fp: c('fator_fora_ponta'), int: c('fator_intermediario'), pt: c('fator_ponta'), cred: c('fator_credito')},
    };
  }

  _run() {
    clearTimeout(this._runTimer);
    this.$('status').textContent = '';
    const val = this._refreshRuleState();
    this.R = null;
    if (!this.D || !this.D.n) {
      this._renderToday();
      if (this.D) this.$('loadMsg').innerHTML = '<div class="msg warn">Nenhum dia no período.</div>';
      return;
    }
    if (val.geral.length) {          // SOC mínimo >= SOC meta: aviso já está em ruleMsg; não simula
      this.$('main').innerHTML = ''; this.$('money').innerHTML = '';
      this.$('notes').innerHTML = `<div class="msg bad">${val.geral.map(esc).join('<br>')}</div>`;
      this._renderToday();
      return;
    }
    let r;
    try { r = simulate(this.D, this._rulesForSim()); }
    catch (err) {
      this.$('notes').innerHTML = `<div class="msg bad">Falha na simulação: ${esc(err && err.message || err)}</div>`;
      return;
    }
    if (r.invalid) {                 // defesa: a validação acima já cobre, mas o simulate é a palavra final
      this.$('main').innerHTML = ''; this.$('money').innerHTML = '';
      this.$('ruleMsg').innerHTML += `<div class="msg bad" role="alert">${esc(r.motivo)}</div>`;
      this.$('apply').disabled = true;
      return;
    }
    this.R = r;
    this._renderMain(r);
    this._renderToday();
    this._renderMoney(r);
    this._renderNotes(r);
  }

  _renderMain(r) {
    const cell = (c, sum, n, grid) => `<td class="${c}${grid ? ' grid' : ''}${Math.round(sum) === 0 ? ' z' : ''}">${br(sum)}<small>(${br(n ? sum / n : 0, 1)})</small></td>`;
    const head1 = GROUPS.map((g, i) => `<th colspan="6" scope="colgroup" class="${g[0]} grp">${g[1]} <span>(${g[2]}) · ${r.days[i]} dias</span></th>`).join('');
    const head2 = GROUPS.map(g => `<th scope="col" class="${g[0]} grid">grid</th>` + ['casa', 'solar', 'injetado'].map(x => `<th scope="col" class="${g[0]}">${x}</th>`).join('') +
      `<th scope="col" class="${g[0]} soc">SOC</th><th scope="col" class="${g[0]}">autonomia</th>`).join('');
    let body = '';
    BANDS.forEach(([l, h], bi) => {
      const tr = FAIXA_TR[bi];
      body += `<tr class="${tr}"><th scope="row" class="band"><b>${l}</b><span>${h}</span></th>` + GROUPS.map((g, gi) => {
        const t = r.T[gi][bi], n = r.days[gi], a = r.auto[gi][bi];
        const ok = n > 0 && t[5] > 0;
        return [0, 1, 2, 3].map(j => cell(g[0], t[j], n, j === 0)).join('') +
          `<td class="${g[0]} soc">${ok ? br(a.soc) + '%' : '—'}</td><td class="${g[0]}">${ok ? hm(a.h) : '—'}</td>`;
      }).join('') + '</tr>';
    });
    body += '<tr class="tot"><th scope="row" class="band"><b>Σ</b><span>Total do período</span></th>' + GROUPS.map((g, gi) => {
      const n = r.days[gi], s = [0, 1, 2, 3].map(j => r.T[gi].reduce((a, t) => a + t[j], 0));
      const w = r.T[gi].reduce((a, t) => a + t[5], 0), so = w ? r.T[gi].reduce((a, t) => a + t[4], 0) / w : NaN;
      return s.map((x, j) => cell(g[0], x, n, j === 0)).join('') + `<td class="${g[0]} soc">${isNaN(so) ? '—' : br(so) + '%'}</td><td class="${g[0]} z">—</td>`;
    }).join('') + '</tr>';
    if (r.rsC) {
      body += '<tr class="money"><th scope="row" class="band"><span><b style="width:auto">R$</b> energia</span></th>' +
        GROUPS.map((g, gi) => `<td colspan="6" class="${g[0]}"><span>sem custo variável</span> <b>${br(r.rsC[gi])}</b> · <span>com custo variável</span> <b>${br(r.rsB[gi])}</b></td>`).join('') + '</tr>';
    }
    const allN = r.days.reduce((a, b) => a + b, 0), tot = [0, 1, 2, 3].map(j => r.T.flat().reduce((a, t) => a + t[j], 0));
    const d = x => br(allN ? x / allN : 0, 1);
    body += `<tr class="year"><th scope="row" class="band"><b>Σ</b><span>Total dos 3 grupos</span></th><td colspan="18">grid <b>${br(tot[0])}</b><span> (${d(tot[0])}/dia)</span> · casa <b>${br(tot[1])}</b><span> (${d(tot[1])})</span> · solar <b>${br(tot[2])}</b><span> (${d(tot[2])})</span> · injetado <b>${br(tot[3])}</b><span> (${d(tot[3])})</span> · em ${allN} dias</td></tr>`;
    this.$('main').innerHTML = `<thead><tr><th rowspan="2" scope="col" class="band">Faixa e horário</th>${head1}</tr><tr>${head2}</tr></thead><tbody>${body}</tbody>`;
  }

  // Estimado por dia de um grupo, tirado da simulação (mesmos números da tabela Estatística).
  _plano(r) {
    const socDia = gi => {
      if (!r || !r.days[gi]) return NaN;
      const peso = r.T[gi].reduce((a, t) => a + t[5], 0);
      return peso ? r.T[gi].reduce((a, t) => a + t[4], 0) / peso : NaN;
    };
    // SOC mínimo e final estimados: da curva horária média do grupo (socHora)
    const socCurva = (gi, ini, fim) => (r && r.days[gi] ? socNaCurva(r.socHora[gi], ini, fim) : {min: NaN, fim: NaN});
    return {
      socDia, socCurva,
      gridHora: r && r.gridHora, socHora: r ? r.socHora.map((c, gi) => (r.days[gi] ? c : c.map(() => NaN))) : null,
      faixa: (gi, bi) => {
        const n = r ? r.days[gi] : 0;
        if (!n || !r.T[gi][bi][5]) return null;
        const t = r.T[gi][bi];
        const c = socCurva(gi, BANDS[bi][2] * 60, bi + 1 < BANDS.length ? BANDS[bi + 1][2] * 60 : 1440);
        const fimH = bi + 1 < BANDS.length ? BANDS[bi + 1][2] : 24;
        return {g: t[0] / n, casa: t[1] / n, s: t[2] / n, x: t[3] / n, soc: r.auto[gi][bi].soc, socMin: c.min, socFim: c.fim, auto: r.auto[gi][bi].h,
                autoFim: Number.isFinite(c.fim) ? r.autonomiaEm(gi, fimH, c.fim) : NaN};
      },
    };
  }

  // Acompanhamento: por faixa, o que aconteceu no período e, entre parênteses, o estimado.
  _renderToday() {
    const T = this.T;
    if (!T) { this.$('today').innerHTML = ''; return; }
    const {r, fixa} = this._ref(), {modo, ancora, days} = T;
    const iv = intervalo(modo, ancora, T.today, this.meta.min_date);
    const etaInv = this._spec.eficiencia_inversor ? this._rulesForSim(fixa ? this.A : this.V).etaInv : 1;
    const plano = this._plano(r);
    const res = resumoDoPeriodo(days, etaInv, BANDS, GROUPS, plano,
      (gi, bi, soc) => (r && r.days[gi] ? r.autonomia(gi, bi, soc) : NaN),
      {media: modo !== 'dia', autoEm: (gi, h, soc) => (r && r.days[gi] ? r.autonomiaEm(gi, h, soc) : NaN)});

    // cabeçalho: um grupo (dia e mês) ou os grupos que o período atravessa (ano)
    const unico = res.grupos.length === 1 ? res.grupos[0] : null;
    const cls = unico === null ? '' : GROUPS[unico][0];
    const nDias = unico !== null && r ? r.days[unico] : 0;
    const titulo = unico === null
      ? `${res.grupos.map(gi => GROUPS[gi][1]).join(' + ')} <span>cada dia no grupo do seu mês</span>`
      : `${GROUPS[unico][1]} <span>(${GROUPS[unico][2]}) · ${nDias} dias${fixa ? ' de 2026' : ''}</span>`;

    this.$('todayInfo').textContent = this._infoPeriodo(T, iv, res);

    const kwh = x => br(x, x >= 1000 ? 0 : 1), pct = x => br(x) + '%';
    const linha = (rot, f, tr, semAuto) => {
      const celulas = ['g', 'casa', 's', 'x'].map((c, j) =>
        celula(`${cls}${j === 0 ? ' grid' : ''}`, f.real[c], f.plano[c], kwh)).join('') +
        celula(`${cls} soc`, f.real.socMin, f.plano.socMin, pct) + celula(cls, f.real.socFim, f.plano.socFim, pct) +
        (semAuto ? `<td class="${cls} z">—</td><td class="${cls} z">—</td>`
          : celula(cls, f.real.auto, f.plano.auto, hm) + celula(cls, f.real.autoFim, f.plano.autoFim, hm));
      const andando = f.estado === 'parcial' ? '<em>em andamento</em>' : '';
      return `<tr class="${tr}"><th scope="row" class="band">${rot}${andando}</th>${celulas}</tr>`;
    };
    let body = '';
    BANDS.forEach(([l, h], bi) => { body += linha(`<b>${l}</b><span>${h}</span>`, res.faixas[bi], FAIXA_TR[bi]); });
    body += linha(`<b>Σ</b><span>${modo === 'dia' ? 'Total do dia' : `Média por dia do ${modo === 'mes' ? 'mês' : 'ano'}`}</span>`, res.total, 'tot', true);

    const head = `<th scope="col" class="${cls} grid">grid</th>` + ['casa', 'solar', 'injetado'].map(x => `<th scope="col" class="${cls}">${x}</th>`).join('') +
      `<th scope="col" class="${cls} soc">SOC mín</th><th scope="col" class="${cls}">SOC final</th><th scope="col" class="${cls}">autonomia média</th><th scope="col" class="${cls}">autonomia final</th>`;
    this.$('today').innerHTML = `<thead><tr><th rowspan="2" scope="col" class="band">Faixa e horário</th>` +
      `<th colspan="8" scope="colgroup" class="${cls} grp">${titulo}</th></tr><tr>${head}</tr></thead><tbody>${body}</tbody>`;

    const val = this._validate();
    const semPlano = r ? res.grupos.filter(gi => !r.days[gi]).map(gi => GROUPS[gi][1]) : [];
    let msg = '';
    if (fixa) msg = r ? '' : '<div class="msg bad">Sem estimado: a base de 2026 não pôde ser simulada.</div>';
    else if (this._loadErr) msg = `<div class="msg bad">Sem estimado: ${esc(this._loadErr)}</div>`;
    else if (val.geral.length || Object.keys(val.campo).length) msg = '<div class="msg warn">Há regras inválidas na aba Planner.</div>';
    else if (semPlano.length) msg = `<div class="msg warn">O período escolhido no Planner não tem dias dos meses do grupo ${esc(semPlano.join(', '))}: sem estimado.</div>`;
    else if (this._dirtyKeys().length) msg = '<div class="msg warn">O estimado usa edições ainda não aplicadas da aba Planner.</div>';
    this.$('todayMsg').innerHTML = msg;

    this._drawSoc(seriesSoc(modo, ancora, days, r ? plano : null, GROUPS));
  }

  _infoPeriodo(T, iv, res) {
    const hhmm = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
    const info = [iv.rotulo];
    const deHoras = T.days.filter(d => d.fonte === '1h').length;
    if (T.modo === 'dia') {
      const d = T.days[0];
      info.push(!d || !d.ate_min ? 'sem dados' : (d.date === T.today ? `dados até ${hhmm(d.ate_min)}` : 'dia encerrado'));
      if (deHoras) info.push('a partir de dados de hora em hora');
      const faltam = d ? meiasHorasSemDado(d) : 0;
      if (faltam) info.push(`faltam ${faltam} meia(s) hora(s) de dados`);
    } else {
      info.push(res.diasComDado ? `média de ${res.diasComDado} dia(s)` : 'sem dados');
      if (res.diasComDado && res.total.estado !== 'parcial' && T.days.some(d => d.date === T.today)) info.push('hoje fora da média');
      if (res.diasComSoc < res.diasComDado) info.push(`SOC real em ${res.diasComSoc} dia(s)`);
      if (deHoras) info.push(deHoras === T.days.length ? 'a partir de dados de hora em hora' : `${deHoras} dia(s) a partir de dados de hora em hora`);
    }
    return info.join(' · ');
  }

  /* ---------- gráfico de SOC ----------------------------------------------------------------- */
  async _drawSoc(s) {
    this._socSeries = s;
    const T = this.T, el = this.$('socChart');
    if (!s || !T) { this._socOpt = null; if (this._chart) this._chart.clear(); return; }
    this._socOpt = this._socOption(s, T.modo);
    this.$('socTitle').textContent = T.modo === 'dia' ? 'SOC da bateria' : 'SOC da bateria · dia médio';
    this.$('socNote').textContent = {
      dia: 'De 00:00 a 24:00. Estimado: média do grupo do mês, de hora em hora. Real: o medido no dia, a cada 5 min (ou de hora em hora em dias antigos).',
      mes: 'Um dia médio do mês, de 00:00 a 24:00. Estimado: a curva do grupo do mês. Real: a média, em cada horário, dos dias com SOC.',
      ano: 'Um dia médio do ano, de 00:00 a 24:00. Estimado: as curvas dos grupos, pesadas pelos dias com SOC. Real: a média desses dias em cada horário.',
    }[T.modo];
    if (!this._echarts) {
      try { this._echarts = await import('./echarts.esm.min.js'); }
      catch (e) { el.textContent = `Não foi possível carregar o gráfico: ${e && e.message || e}`; return; }
    }
    if (!this._ro) {
      this._ro = new ResizeObserver(() => this._paintSoc());   // também quando a aba volta a ficar visível
      this._ro.observe(el);
    }
    this._paintSoc();
  }

  _paintSoc() {
    const el = this.$('socChart');
    if (!this._booted || !this._echarts || !el.clientWidth) return;   // aba escondida: desenha depois
    if (!this._chart) this._chart = this._echarts.init(el, null, {renderer: 'canvas'});
    this._chart.resize();
    if (this._socOpt) this._chart.setOption(this._socOpt, true);
  }

  _socOption(s, modo) {
    const corEst = COR[grupoDoEstimado(modo, this.T.ancora, GROUPS)] || COR.est;
    const cap = this._spec.capacidade ? this._rulesForSim().cap : null;
    const hhmm = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(Math.round(m % 60)).padStart(2, '0');
    const valor = v => (v === null || v === undefined || !Number.isFinite(v) ? '—'
      : `${br(v)}%${cap ? ` · ${br(v * cap / 100, 1)} kWh` : ''}`);
    const linha = (name, color, data, extra) => ({
      name, type: 'line', data, smooth: true, connectNulls: false,
      showSymbol: false, symbolSize: 8, itemStyle: {color}, lineStyle: {width: 2, color}, ...extra,
    });
    const grid = this.verGrid;
    const kwh = v => (v === null || v === undefined || !Number.isFinite(v) ? '—' : `${br(v, 2)} kWh`);
    // grid: duas cores próprias, tracejadas e finas, no eixo da direita
    const fina = (name, color, data) => linha(name, color, data,
      {yAxisIndex: 1, z: 4, smooth: 0.3, lineStyle: {width: 1.5, color, type: 'dashed'}});
    const eixo = {axisLine: {lineStyle: {color: COR.grade}}, axisLabel: {color: COR.eixo}, axisTick: {show: false}};
    return {
      animation: false,
      grid: {left: 48, right: 56, top: 40, bottom: 32},
      legend: {top: 8, textStyle: {color: COR.texto}, data: ['Estimado', 'Real', ...(grid ? ['Grid estimado', 'Grid real'] : [])]},
      tooltip: {
        trigger: 'axis', backgroundColor: COR.caixa, borderColor: COR.grade, textStyle: {color: COR.texto},
        axisPointer: {type: 'line', lineStyle: {color: COR.eixo}},
        formatter: ps => {
          if (!ps.length) return '';
          const x = ps[0].axisValue;
          const titulo = hhmm(x), est = valorEm(s.estimado, x), real = valorEm(s.real, x, 90);
          const ponto = cor => `<span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${cor};margin-right:6px"></span>`;
          return `${titulo}<br>${ponto(COR.real)}Real <b>${valor(real)}</b><br>${ponto(corEst)}Estimado <b>${valor(est)}</b>`
            + (grid ? `<br>${ponto(COR.gridReal)}Grid real <b>${kwh(valorEm(s.gridReal, x, 45))}</b><br>${ponto(COR.gridEst)}Grid estimado <b>${kwh(valorEm(s.gridEstimado, x, 45))}</b>` : '');
        },
      },
      xAxis: {type: 'value', min: 0, max: 1440, interval: this.$('socChart').clientWidth < 600 ? 360 : 180, ...eixo,
              axisLabel: {color: COR.eixo, formatter: hhmm}, splitLine: {show: false}},
      yAxis: [{type: 'value', min: 0, max: 100, interval: 25, axisLabel: {color: COR.eixo, formatter: '{value}%'},
               splitLine: {lineStyle: {color: COR.grade}}},
              {type: 'value', show: grid, ...faixaEixo([s.gridEstimado, s.gridReal]), splitLine: {show: false},
               axisLabel: {color: COR.eixo, formatter: v => br(v, 1), showMinLabel: false, showMaxLabel: false}, name: 'kWh', nameTextStyle: {color: COR.eixo}}],
      series: [
        linha('Estimado', corEst, s.estimado, {z: 2, areaStyle: {color: corEst, opacity: 0.14}}),
        linha('Real', COR.real, modo === 'dia' ? suavizar(s.real, 10) : s.real, {z: 3, lineStyle: {width: 3, color: COR.real}}),
        ...(grid ? [fina('Grid estimado', COR.gridEst, s.gridEstimado), fina('Grid real', COR.gridReal, s.gridReal)] : []),
        // divisas das faixas a–g (início de cada faixa depois da primeira), tracejado fino; fora da legenda e do tooltip
        {name: 'Faixas', type: 'line', data: [], silent: true, tooltip: {show: false},
         markLine: {silent: true, symbol: 'none', label: {show: false}, animation: false,
                    lineStyle: {color: COR.eixo, width: 1, type: 'dashed', opacity: 0.6},
                    data: BANDS.slice(1).map(b => ({xAxis: b[2] * 60}))}},
      ],
    };
  }

  // Estimado base anual = período simulado + média diária do último mês × dias que faltam para 365.
  _renderMoney(r) {
    if (!r.rsC) {
      this.$('money').innerHTML = `<div class="msg warn">Sem custo: ${esc(this.D.aviso_contas || 'nenhuma conta da EDP utilizável.')} Os kWh acima continuam valendo.</div>`;
      return;
    }
    const allN = r.days.reduce((a, b) => a + b, 0), rest = Math.max(0, YEAR - allN);
    const fx = r.fixed || 0;
    const C = r.rsC.reduce((a, b) => a + b, 0) + fx, B = r.rsB.reduce((a, b) => a + b, 0) + fx;
    // `dec` = acumulado do último mês (dezembro, no simulate). Período sem esse mês: média do período todo.
    const dcC = r.dec && r.dec.n ? r.dec.c / r.dec.n : (C - fx) / allN, dcB = r.dec && r.dec.n ? r.dec.b / r.dec.n : (B - fx) / allN;
    const fixDia = allN ? fx / allN : 0;
    const xC = C + (dcC + fixDia) * rest, xB = B + (dcB + fixDia) * rest;
    const dif = (b, c) => `diferença <b>R$ ${b >= c ? '+' : '−'}${br(Math.abs(b - c), 2)}</b>`;
    const ano = this.to.slice(0, 4);
    this.$('money').innerHTML = `<p class="kyear">Estimado base anual (${esc(ano)}): <b>sem custo variável ${brl(xC)}</b> · <b>com custo variável ${brl(xB)}</b> · ${dif(xB, xC)}</p>` +
      `<p class="note">${allN} dias simulados${rest ? ` + média diária de dezembro × ${rest} dias que faltam para ${YEAR}` : ''}; inclui R$ ${br(fx, 2)} de taxas fixas do período.</p>`;
  }

  _renderNotes(r) {
    const D = this.D, R = this._rulesForSim();
    const allN = r.days.reduce((a, b) => a + b, 0);
    const full = r.fullBy.reduce((a, b) => a + b, 0), sun = r.sunList, low = sun.filter(x => x[1] <= R.socMin * 100 + 5).length;
    const sunAvg = GROUPS.map((g, i) => `${g[1].toLowerCase()} ${r.days[i] ? br(r.sunSoc[i]) + '%' : '—'}`).join(', ');
    const origem = {attrs: 0, estado: 0, mediana: 0};
    (D.fc || []).forEach(f => { origem[f[2]] = (origem[f[2]] || 0) + 1; });
    const parts = [];
    parts.push(`<p class="note"><b>Comportamento da bateria com estas regras:</b> chegou ao SOC meta em ${full} de ${allN} dias. SOC médio ao nascer do sol: ${sunAvg}. Chegou a até ${br(R.socMin * 100 + 5)}% em ${low} manhãs (${br(sun.length ? 100 * low / sun.length : 0)}%). Carregou ${br(r.chg)} kWh e descarregou ${br(r.dis)} kWh no período.</p>`);
    parts.push('<p class="note"><b>grid</b>: consumido da rede. <b>casa</b>: consumo total (rede − injetado + saída do inversor). <b>solar</b>: geração em CC. <b>injetado</b>: enviado à rede. A casa e o solar são os reais; mudam só a bateria, a rede e o injetado. A simulação é hora a hora e mantém as trocas com a rede dentro de cada hora como ocorreram.</p>');
    const est = [];
    if (origem.estado) est.push(`${origem.estado} dia(s) só têm o valor gravado de um dos cenários da Solcast (P10 até 24/11/2026, P50 depois); o outro foi estimado pela relação P50/P10 dos dias em que ambos existem`);
    if (origem.mediana) est.push(`${origem.mediana} dia(s) sem nenhuma previsão gravada usaram a mediana do mês`);
    parts.push(`<p class="note"><b>Previsões</b>: a previsão de cada dia é a da Solcast registrada na noite anterior, distribuída pelas horas conforme a geração média do mês. ${est.length ? est.join('; ') + '. ' : ''}A confiança da previsão não ficou registrada e não entra nas regras.</p>`);
    parts.push('<p class="note"><b>Autonomia</b>: só bateria, sem sol, consumo médio por hora dos circuitos DJT PVAC-110 e PVAC-220 no grupo de meses, a partir do início da faixa e até o SOC mínimo. Nas faixas b e c, com sol, ela seria maior.</p>');
    if (r.rsC) {
      parts.push(`<p class="note"><b>R$</b>: preços e bandeiras de cada fatura EDP (com impostos), kWh ajustados ao medidor fatura a fatura e taxas fixas de R$ ${br(r.fixed || 0, 2)} no período. <b>Sem custo variável</b> é a tarifa convencional; <b>com custo variável</b> aplica os fatores da Tarifa Branca da tabela de regras. ` +
        `Contas usadas: ${(D.bills_used || []).length ? (D.bills_used || []).map(esc).join(', ') : 'nenhuma'}.${D.borrowed_days ? ` ${D.borrowed_days} de ${D.n} dias usaram preço emprestado de outra conta (fora do período de qualquer conta lida).` : ''}</p>`);
    }
    if (D.aviso_contas) parts.push(`<div class="msg warn">${esc(D.aviso_contas)}</div>`);
    if ((D.gaps || []).length) {
      const g = D.gaps;
      parts.push(`<p class="note"><b>Dados faltando</b>: ${g.length} dia(s) com horas ou previsão sem registro (horas contadas como zero; previsão pela mediana do mês): ${g.slice(0, 8).map(dmy).join(', ')}${g.length > 8 ? '…' : ''}.</p>`);
    }
    this.$('notes').innerHTML = parts.join('');
  }

  /* ---------- contas da EDP ------------------------------------------------------------------ */
  async _loadBills() {
    try {
      const res = await this._ws('bills');
      this.bills = res.contas || [];
      this._billErro = res.erro; this._billFalhas = res.falhas || [];
    } catch (err) {
      this.bills = [];
      this.$('billMsg').innerHTML = `<div class="msg bad">Não foi possível ler as contas: ${esc(EnergyPlannerView._erros(err).join('; '))}</div>`;
    }
    this._renderBills();
    this._loadHa();               // sem await: o recorder demora mais que o contas.json
    if (this._admin) this._loadRoi();
  }

  async _loadRoi() {
    try {
      const r = await this._ws('bills_roi');
      this.roi = r.investimento ? r : null;
      this._roiErro = r.erro;
    } catch (err) {                       // mantém o último cálculo na tela
      this._roiErro = `Sem atualizar o payback: ${EnergyPlannerView._erros(err).join('; ')}`;
    }
    this._renderBills();
  }

  _resumoRoi() {
    const aviso = this._roiErro ? `<div class="msg warn">${esc(this._roiErro)}</div>` : '';
    const ult = this.roi && Object.keys(this.roi.linhas).sort().pop();
    if (!ult) return aviso;
    const l = this.roi.linhas[ult], base = this.roi.investimento.data;
    const quando = k => {
      const v = l[k];
      if (v.falta <= 0) return '<b>já pago</b>';
      if (!v.previsao) return '<b>não se paga</b>';
      const m = (v.previsao.slice(0, 4) - base.slice(0, 4)) * 12 + (v.previsao.slice(5) - base.slice(5));
      return `<b>${mmaaaa(v.previsao)}</b> (${Math.floor(m / 12)} anos e ${m % 12} meses)`;
    };
    return aviso + `<p><b>Payback descontado pela inflação</b>, contado de ${mmaaaa(base)}: geração ${quando('geracao')}, armazenamento ${quando('armazenamento')}.</p>`;
  }

  async _loadHa() {
    try {
      this.ha = (await this._ws('bills_ha')).periodos || {};
    } catch (err) {
      this.ha = {};
      this.$('billMsg').innerHTML += `<div class="msg warn">Sem as colunas do HA: ${esc(EnergyPlannerView._erros(err).join('; '))}</div>`;
    }
    this._renderBills();
  }

  _renderBills() {
    const adm = this._admin;
    this.$('upload').disabled = !adm; this.$('scan').disabled = !adm;
    this.$('upload').title = this.$('scan').title = adm ? '' : 'Só administradores';
    let msg = '';
    if (this._billErro) msg += `<div class="msg warn">Arquivo de contas ${esc(this._billErro)}: o Planner mostra só kWh, sem R$.</div>`;
    if ((this._billFalhas || []).length) msg += `<div class="msg warn">${this._billFalhas.length} arquivo(s) não puderam ser lidos: ${this._billFalhas.map(f => esc(f.arquivo || '?') + (f.motivo ? ' (' + esc(f.motivo) + ')' : '')).join(', ')}.</div>`;
    if (!this._billMsgKeep) this.$('billMsg').innerHTML = msg;
    const porMes = new Map((this.bills || []).map(c => [c.referencia, c]));
    const agora = new Date();
    const mesAtual = `${agora.getFullYear()}-${String(agora.getMonth() + 1).padStart(2, '0')}`;
    // conta fora do intervalo (ex.: referência à frente do mês corrente) continua aparecendo
    const meses = [...new Set([...mesesAte(CONTAS_DESDE, mesAtual), ...porMes.keys()])].sort().reverse();
    const erros = errosDasContas(this.bills || []);
    // o grupo Erro só aparece quando alguma conta diverge; a conferência é sempre feita
    const colsErro = [...erros.values()].some(e => e.saldo !== null || e.cobrado !== null || e.credito !== null)
      ? ['saldo', 'cobrado', 'credito'] : [];
    const erro = (d, borda) => `<td class="n${borda}">${d === null ? '' : `<span class="tag chk">${d > 0 ? '+' : '−'}${br(Math.abs(d), 0)}</span>`}</td>`;
    // totais: só fluxos do mês (saldo e crédito são estoque, somar não tem sentido)
    // e só a partir da primeira conta com o sistema fotovoltaico (injeção ou compensação)
    const fv = [...porMes.values()].filter(c => Number(c.injetado_mes_kwh) > 0 || Number(c.compensado_kwh) > 0)
      .map(c => c.referencia).sort()[0];
    const soma = {};
    let mes = '';                                       // referência da linha sendo montada
    const somar = (campo, v) => {
      if ((fv && mes < fv) || v === null || v === undefined || !isFinite(Number(v))) return;
      soma[campo] = (soma[campo] || 0) + Number(v);
    };
    const classe = ref => (ref.endsWith('-01') ? ' class="ano"' : '');     // ordem decrescente: fim do ano
    const linhasRoi = (this.roi || {}).linhas || {};
    const ultRoi = Object.keys(linhasRoi).sort().pop();
    const colsRoi = ultRoi ? COLUNAS_ROI : [];
    const celRoi = (l, col) => {
      if (!l) return `<td class="${col.cls}"></td>`;
      const v = col.f(l);
      if (col.tipo === 'data') {
        const t = v.falta <= 0 ? 'pago' : v.previsao ? mmaaaa(v.previsao) : 'não se paga';
        return `<td class="${col.cls}">${l.economia === null ? '' : t}</td>`;
      }
      if (col.tipo === 'prazo') {              // do investimento até o % pago chegar a 100
        const fim = l[v].falta <= 0 ? Object.keys(linhasRoi).sort().find(r => linhasRoi[r][v].falta <= 0) : l[v].previsao;
        return `<td class="${col.cls}">${l.economia === null || !fim ? '' : prazo(this.roi.investimento.data, fim)}</td>`;
      }
      if (col.tipo === 'pct') return `<td class="${col.cls}">${v === null ? '' : br(v, 1) + '%'}</td>`;
      const prov = l.ipca_provisorio && col.titulo.includes('IPCA') ? '<span title="IPCA do mês ainda não publicado: média dos 12 últimos">*</span>' : '';
      return `<td class="${col.cls}">${v === null || v === undefined ? '' : (v < 0 ? '−' : '') + br(Math.abs(v), 0) + prov}</td>`;
    };
    const roiCels = ref => colsRoi.map(col => celRoi(linhasRoi[ref], col)).join('');
    const rows = meses.map(ref => {
      mes = ref;
      const c = porMes.get(ref);
      if (!c) return `<tr${classe(ref)}><td>${esc(ref)}</td>${'<td></td>'.repeat(COLUNAS_KWH.length + 5 + colsErro.length)}${roiCels(ref)}</tr>`;
      const p = c.periodo || {}, v = c.validacao || {};
      let st;
      if (c.confirmada) st = '<span class="tag ok">confirmada</span>';
      else if (v.ok) st = '<span class="tag ok">ok</span>';
      else st = `<span class="tag chk">a conferir</span>${(v.observacoes || []).map(o => `<div class="dim">${esc(o)}</div>`).join('')}` +
        (adm ? `<div><button type="button" class="sec" data-ref="${esc(c.referencia)}">Confirmar</button></div>` : '');
      // kWh do balanço de créditos (edp_reader._balanco); campo que a conta não traz fica "—"
      const k = v => (v === null || v === undefined || !isFinite(Number(v)) ? '—' : br(Number(v), 0));
      // o PDF não imprime o saldo anterior: entra o crédito do mês anterior, marcado como calculado
      const herdado = k(c.saldo_anterior_kwh) === '—' ? creditoAnterior(porMes, ref) : null;
      const h = (this.ha || {})[ref] || {};
      const dica = h.hora_inicio === undefined ? '' : (h.falhas ? `incompleto: ${h.falhas} dia(s) sem medição no HA; ` : '') +
        `leitura dividida às ${h.hora_inicio}h de ${dm(p.inicio)} e às ${h.hora_fim}h de ${dm(p.fim)}`;
      const erroHa = lado => {
        const edp = c[EDP_DO_HA[lado]], meu = h[lado];
        if (edp === null || edp === undefined || meu === null || meu === undefined) return '<td class="n eha"></td>';
        // negativo = perda para nós: a EDP creditou menos que injetamos, ou cobrou mais que consumimos
        const dif = lado === 'injecao' ? edp - meu : meu - edp;
        somar(`dif:${lado}`, dif);
        const d = Math.round(dif);
        if (!d) return '<td class="n eha"></td>';
        return `<td class="n eha" title="${esc(dica)}"><span class="tag eha${d > 0 ? ' pos' : ''}">${d > 0 ? '+' : '−'}${br(Math.abs(d), 0)}${h.falhas ? '!' : ''}</span></td>`;
      };
      for (const [campo] of COLUNAS_KWH) {
        if (campo.startsWith('ha:')) somar(campo, h[campo.slice(3)]);
        else if (!campo.startsWith('dif:') && !campo.startsWith('saldo_')) somar(campo, c[campo]);
      }
      somar('total', c.total);
      const kwh = COLUNAS_KWH.map(([campo], i) => campo.startsWith('dif:') ? erroHa(campo.slice(4)) : campo.startsWith('ha:')
        ? `<td class="n ha" title="${esc(dica)}">${k(h[campo.slice(3)])}${h.falhas && h[campo.slice(3)] !== null ? '!' : ''}</td>`
        : `<td class="n${i ? '' : ' kw'}">${campo === 'saldo_anterior_kwh' && herdado !== null
        ? `<span class="calc" title="não vem na fatura: é o crédito do mês anterior">${br(herdado, 0)}*</span>` : k(c[campo])}</td>`).join('');
      return `<tr${classe(ref)}><td>${esc(c.referencia)}</td><td>${dm(p.inicio)} – ${dm(p.fim)}</td>` + kwh +
        `<td class="n kw">${brl(Number(c.total) || 0)}</td><td>${esc((c.fonte || '').toUpperCase())}</td><td>${st}</td>` + colsErro.map((k, i) => erro(erros.get(ref)[k], i ? '' : ' kw')).join('') +
        `<td>${adm && c.pdf ? `<button type="button" class="sec" data-pdf="${esc(c.referencia)}">Ver PDF</button>` : ''}</td>${roiCels(ref)}</tr>`;
    }).join('');
    const totais = COLUNAS_KWH.map(([campo], i) => {
      const v = soma[campo], n = v === undefined ? null : Math.round(v);
      const cls = `n${i ? '' : ' kw'}${campo.startsWith('ha:') ? ' ha' : campo.startsWith('dif:') ? (n > 0 ? ' eha pos' : ' eha') : ''}`;
      const sinal = campo.startsWith('dif:') && n > 0 ? '+' : n < 0 ? '−' : '';
      return `<td class="${cls}">${n === null || (campo.startsWith('dif:') && !n) ? '' : sinal + br(Math.abs(n), 0)}</td>`;
    }).join('');
    const linhaTotal = `<tr class="tot"><td colspan="2">${fv ? `Fotovoltaico ${fv.slice(5)}/${fv.slice(0, 4)}` : 'Total'}</td>${totais}<td class="n kw">${brl(soma.total || 0)}</td>` +
      '<td></td><td></td>' + colsErro.map((_, i) => `<td${i ? '' : ' class="kw"'}></td>`).join('') + '<td></td>' + colsRoi.map(col => {
        if (col.tipo !== 'fluxo') return celRoi(linhasRoi[ultRoi], col);   // posição atual
        const t = Object.values(linhasRoi).reduce((a, l) => a + (l.economia === null ? 0 : col.f(l)), 0);
        return `<td class="${col.cls}">${br(t, 0)}</td>`;
      }).join('') + '</tr>';
    this.$('bills').innerHTML = '<thead><tr><th rowspan="2">Referência</th><th rowspan="2">Período</th>' +
      `<th colspan="${COLUNAS_KWH.length}" class="c kw">kWh</th>` +
      '<th rowspan="2" class="n kw">Total</th><th rowspan="2">Origem</th><th rowspan="2">Validação</th>' +
      (colsErro.length ? '<th colspan="3" class="c kw">Erro (kWh)</th>' : '') + '<th rowspan="2" class="kw">PDF</th>' +
      (colsRoi.length ? GRUPOS_ROI.map(([nome, cls, cols]) => `<th colspan="${cols.length}" class="c kw ${cls}">${nome}</th>`).join('') : '') + '</tr>' +
      `<tr>${COLUNAS_KWH.map(([campo, nome], i) => `<th class="n${i ? '' : ' kw'}${campo.startsWith('ha:') ? ' ha' : campo.startsWith('dif:') ? ' eha' : ''}">${nome}</th>`).join('')}${colsErro.length ? '<th class="n kw">saldo</th><th class="n">cobrado</th><th class="n">crédito</th>' : ''}${colsRoi.map(col => `<th class="n ${col.cls}">${col.titulo}</th>`).join('')}</tr></thead>` +
      `<tbody>${linhaTotal}${rows}</tbody>`;
    this.$('roiResumo').innerHTML = this._resumoRoi();
    this.$('roiNota').innerHTML = colsRoi.length ? NOTA_ROI : '';
  }

  // Janela própria. Ela é aberta ainda dentro do clique (senão o navegador bloqueia) e só depois
  // recebe a URL assinada pelo HA: um GET de janela não leva o cabeçalho Authorization.
  async _openPdf(ref) {
    const w = window.open('', `energy-conta-${ref}`, 'popup,width=900,height=1000');
    if (!w) {
      this.$('billMsg').innerHTML = '<div class="msg warn">O navegador bloqueou a janela. Libere pop-ups para este endereço e clique de novo.</div>';
      return;
    }
    w.opener = null;
    try {
      const {path} = await this._hass.callWS({type: 'auth/sign_path', path: `/api/energy_analytics/bills/${ref}.pdf`, expires: 60});
      w.location.replace(new URL(path, window.location.origin).href);
      w.focus();
    } catch (err) {
      w.close();
      this.$('billMsg').innerHTML = `<div class="msg bad">Não foi possível abrir o PDF de ${esc(ref)}: ${esc(EnergyPlannerView._erros(err).join('; '))}</div>`;
    }
  }

  async _afterBillsChange() {
    await this._loadBills();
    await this._loadData();       // o custo por dia depende das contas
  }

  async _token() {
    const auth = this._hass && this._hass.auth;
    if (auth && auth.expired && auth.refreshAccessToken) await auth.refreshAccessToken();
    return auth && auth.data && auth.data.access_token;
  }

  async _upload() {
    const files = [...this.$('file').files];
    this.$('file').value = '';
    if (!files.length) return;
    this.$('upload').disabled = true;
    this.$('billStatus').textContent = 'Enviando…';
    const out = []; let gravou = false;
    // Pré-checagem (o backend valida de novo): só .pdf/.xml e até 10 MB.
    const validos = [];
    for (const f of files) {
      if (!/\.(pdf|xml)$/i.test(f.name)) out.push({ok: false, txt: `${f.name}: só são aceitos arquivos .pdf ou .xml.`});
      else if (f.size > 10 * 1024 * 1024) out.push({ok: false, txt: `${f.name}: arquivo maior que 10 MB.`});
      else validos.push(f);
    }
    try {
      const token = await this._token();
      for (const f of validos) {
        const fd = new FormData();
        fd.append('file', f);
        try {
          const resp = await fetch('/api/energy_analytics/bills', {method: 'POST', headers: {Authorization: `Bearer ${token}`}, body: fd});
          let j = null;
          try { j = await resp.json(); } catch (e) { /* corpo não-JSON */ }
          const acao = j && j.acao || 'recusar';
          if (acao === 'gravar') gravou = true;
          out.push({ok: acao !== 'recusar', txt: `${f.name}: ${(j && j.mensagem) || ('erro ' + resp.status)}`});
        } catch (e) {
          out.push({ok: false, txt: `${f.name}: falha de rede ao enviar.`});
        }
      }
      if (gravou) {   // o envio NÃO regrava o contas.json: relê a pasta
        try { await this._ws('bills_scan'); } catch (err) { out.push({ok: false, txt: 'Enviado, mas a leitura da pasta falhou: ' + EnergyPlannerView._erros(err).join('; ')}); }
      }
    } finally {
      this.$('billStatus').textContent = '';
      this._admin && (this.$('upload').disabled = false);
    }
    this._billMsgKeep = true;
    this.$('billMsg').innerHTML = out.map(o => `<div class="msg ${o.ok ? 'ok' : 'bad'}">${esc(o.txt)}</div>`).join('');
    if (gravou) await this._afterBillsChange(); else await this._loadBills();
    this._billMsgKeep = false;
  }

  async _scan() {
    this.$('scan').disabled = true;
    this.$('billStatus').textContent = 'Lendo a pasta…';
    let html = '';
    try {
      const res = await this._ws('bills_scan');
      const lidas = res.lidas_agora || [], falhas = res.falhas || [];
      html = `<div class="msg ok">${lidas.length ? `Lidas agora: ${lidas.map(esc).join(', ')}.` : 'Nenhuma conta nova.'} Total de contas: ${res.total}.</div>` +
        (falhas.length ? `<div class="msg warn">${falhas.length} arquivo(s) não puderam ser lidos.</div>` : '');
    } catch (err) {
      html = `<div class="msg bad">Não foi possível ler a pasta: ${esc(EnergyPlannerView._erros(err).join('; '))}</div>`;
    }
    this.$('billStatus').textContent = '';
    this._admin && (this.$('scan').disabled = false);
    this._billMsgKeep = true;
    this.$('billMsg').innerHTML = html;
    await this._afterBillsChange();
    this._billMsgKeep = false;
  }

  async _confirmBill(ref, btn) {
    btn.disabled = true;
    try {
      await this._ws('bill_confirm', {referencia: ref});
    } catch (err) {
      btn.disabled = false;
      this.$('billMsg').innerHTML = `<div class="msg bad">Não foi possível confirmar ${esc(ref)}: ${esc(EnergyPlannerView._erros(err).join('; '))}</div>`;
      return;
    }
    this._billMsgKeep = false;
    await this._afterBillsChange();
  }
}

if (!customElements.get('energy-planner-view')) customElements.define('energy-planner-view', EnergyPlannerView);
