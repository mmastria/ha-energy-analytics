// Resumo do que aconteceu, por faixa horária, e curvas de SOC, a partir de um dia de planner_days:
// {date, ate_min, soc?, slots: [48 x (null | [rede, injetado, solar, carga, descarga, soc|null])]}.
// Slots de 30 min: toda fronteira de faixa (16:30, 17:30, ...) cai numa fronteira de slot.
// BANDS e GROUPS vêm de planner_sim.js por parâmetro (um import estático perderia o ?v= do cache).

export function grupoDaData(iso, GROUPS) {
  const mes = Number(iso.slice(5, 7));
  return GROUPS.findIndex(g => g[3].includes(mes));
}

function somar(slots, ini, fim, ateMin, etaInv) {
  if (ateMin <= ini * 30) return {estado: 'futuro', g: null, casa: null, s: null, x: null, soc: null, socMin: null, socFim: null, k: 0};
  const r = {estado: ateMin >= fim * 30 ? 'completo' : 'parcial', g: 0, casa: 0, s: 0, x: 0, soc: null, socMin: null, socFim: null, k: 0, nSoc: 0};
  let soma = 0, n = 0;
  for (let k = ini; k < fim; k++) {
    if (!slots[k]) continue;
    const [g, x, s, c, b, soc] = slots[k];
    r.k++;
    r.g += g; r.x += x; r.s += s;
    r.casa += Math.max(0, g - x + etaInv * (s + b - c));   // mesma conta da casa no simulate()
    if (soc !== null) {
      soma += soc; n++;
      r.socMin = r.socMin === null ? soc : Math.min(r.socMin, soc);
      r.socFim = soc;                     // o último slot com SOC (na faixa em andamento, o atual)
    }
  }
  if (n) r.soc = soma / n;
  r.nSoc = n;
  return r;
}

export function resumoDoDia(dia, etaInv, BANDS) {
  const ate = dia.ate_min;
  const faixas = BANDS.map((b, i) => somar(dia.slots, b[2] * 2, i + 1 < BANDS.length ? BANDS[i + 1][2] * 2 : 48, ate, etaInv));
  const total = somar(dia.slots, 0, 48, ate, etaInv);
  // SOC mínimo e final: com a curva fina do dia (só no pedido de um dia), pelas leituras dela; senão
  // pelos slots de 30 min. A média (soc, que a autonomia usa) continua saindo dos slots.
  if (dia.soc && dia.soc.length) {
    const fino = (r, ini, fim) => {
      const v = dia.soc.filter(([x, y]) => x >= ini && x < fim && y !== null && y !== undefined);
      if (r.estado === 'futuro' || !v.length) return;
      r.socMin = Math.min(...v.map(p => p[1]));
      r.socFim = v[v.length - 1][1];
    };
    BANDS.forEach((b, i) => fino(faixas[i], b[2] * 60, i + 1 < BANDS.length ? BANDS[i + 1][2] * 60 : 1440));
    fino(total, 0, 1440);
  }
  return {faixas, total};
}

// SOC mínimo e final de uma curva horária [0..24] (% na virada de cada hora) entre iniMin e fimMin:
// final = o valor no fim (interpolado na meia hora); mínimo = o menor entre as viradas de dentro e o fim.
export function socNaCurva(curva, iniMin, fimMin) {
  if (!curva) return {min: NaN, fim: NaN};
  const pts = curva.map((v, h) => [h * 60, v]);
  const fim = valorEm(pts, fimMin);
  const dentro = pts.filter(([x]) => x > iniMin && x < fimMin).map(p => p[1]);
  const todos = [...dentro, fim].filter(v => v !== null && v !== undefined);
  return {min: todos.length && todos.every(Number.isFinite) ? Math.min(...todos) : NaN, fim: Number.isFinite(fim) ? fim : NaN};
}

// Célula no formato da tabela Estatística: valor principal (real) e, entre parênteses, o estimado.
export function celula(classe, real, plano, fmt) {
  const v = x => (Number.isFinite(x) ? fmt(x) : '—');
  const zero = Number.isFinite(real) && fmt(real) === fmt(0) ? ' z' : '';
  return `<td class="${classe}${zero}">${v(real)}<small>(${v(plano)})</small></td>`;
}

export function meiasHorasSemDado(dia) {
  return dia.slots.slice(0, Math.floor(dia.ate_min / 30)).filter(s => !s).length;
}

/* ---------- períodos: dia, mês e ano (datas ISO, contas em UTC) ---------- */

export const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];

const isoDe = (a, m, d) => new Date(Date.UTC(a, m, d)).toISOString().slice(0, 10);
const partes = iso => [Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))];
const diasNoMes = (a, m) => new Date(Date.UTC(a, m + 1, 0)).getUTCDate();

export function intervalo(modo, ancora, hoje, minData) {
  const [a, m, d] = partes(ancora);
  let ini = ancora, fim = ancora, rotulo = `${ancora.slice(8, 10)}/${ancora.slice(5, 7)}/${a}`;
  if (modo === 'mes') { ini = isoDe(a, m, 1); fim = isoDe(a, m + 1, 0); rotulo = `${MESES[m]}/${a}`; }
  if (modo === 'ano') { ini = isoDe(a, 0, 1); fim = isoDe(a, 11, 31); rotulo = String(a); }
  return {ini: ini < minData ? minData : ini, fim: fim > hoje ? hoje : fim, rotulo};
}

export function passo(modo, ancora, n) {
  const [a, m, d] = partes(ancora);
  if (modo === 'dia') return isoDe(a, m, d + n);
  const alvo = new Date(Date.UTC(modo === 'mes' ? a : a + n, modo === 'mes' ? m + n : m, 1));
  const ano = alvo.getUTCFullYear(), mes = alvo.getUTCMonth();
  return isoDe(ano, mes, Math.min(d, diasNoMes(ano, mes)));
}

const media = v => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : null);

// Real = soma dos dias, ou média por dia com {media: true} (SOC e autonomia: sempre média). Estimado =
// a mesma conta, sobre OS MESMOS dias, da média por dia do grupo do mês de cada um. Faixa que nenhum dia alcançou
// ainda (futura) mostra o estimado de todos os dias pedidos.
// plano = {faixa(gi, bi) -> {g,casa,s,x,soc,auto} | null, socDia(gi) -> % | NaN}
// autoEm(gi, hora decimal, soc) -> horas: a autonomia no fim da faixa (na faixa em andamento, agora).
export function resumoDoPeriodo(dias, etaInv, BANDS, GROUPS, plano, autoReal, {media: porDia = false, autoEm = null} = {}) {
  // média por dia (mês/ano): o dia em andamento fica de fora enquanto houver dia encerrado
  const fechados = dias.filter(d => d.ate_min >= 1440 && d.slots.some(Boolean));
  const usados = porDia && fechados.length ? fechados : dias;
  const itens = usados.map(d => ({gi: grupoDaData(d.date, GROUPS), ate: d.ate_min, r: resumoDoDia(d, etaInv, BANDS)}));
  const com = itens.filter(i => i.r.total.k > 0);
  const CAMPOS = ['g', 'casa', 's', 'x'];

  const juntar = (lista, pega, planoDe) => {
    const tem = lista.filter(i => pega(i).k > 0);
    const real = {soc: null, auto: NaN}, est = {};
    for (const c of CAMPOS) {
      real[c] = tem.length ? tem.reduce((a, i) => a + pega(i)[c], 0) / (porDia ? tem.length : 1) : null;
      const base = tem.length ? tem : lista;
      est[c] = base.length ? base.reduce((a, i) => a + (planoDe(i.gi)?.[c] ?? NaN), 0) / (porDia ? base.length : 1) : NaN;
    }
    const comSoc = tem.filter(i => pega(i).soc !== null);
    const soma = comSoc.reduce((a, i) => a + pega(i).soc * pega(i).nSoc, 0);
    const n = comSoc.reduce((a, i) => a + pega(i).nSoc, 0);
    real.soc = n ? soma / n : null;
    real.socMin = media(comSoc.map(i => pega(i).socMin));    // média por dia do mínimo e do final
    real.socFim = media(comSoc.map(i => pega(i).socFim));
    const base = comSoc.length ? comSoc : (tem.length ? tem : lista);
    est.soc = media(base.map(i => planoDe(i.gi)?.soc ?? NaN)) ?? NaN;
    est.socMin = media(base.map(i => planoDe(i.gi)?.socMin ?? NaN)) ?? NaN;
    est.socFim = media(base.map(i => planoDe(i.gi)?.socFim ?? NaN)) ?? NaN;
    return {tem, comSoc, base, real, plano: est};
  };

  const estadoDe = (lista, pega) => {
    const estados = lista.map(i => pega(i).estado);
    if (estados.includes('parcial')) return 'parcial';
    return estados.length && estados.every(e => e === 'futuro') ? 'futuro' : 'completo';
  };

  const faixas = BANDS.map((_, bi) => {
    const pega = i => i.r.faixas[bi];
    const f = juntar(itens, pega, gi => plano.faixa(gi, bi));
    f.plano.auto = media(f.base.map(i => plano.faixa(i.gi, bi)?.auto ?? NaN)) ?? NaN;
    f.real.auto = media(f.comSoc.map(i => autoReal(i.gi, bi, pega(i).soc))) ?? NaN;
    const fimH = bi + 1 < BANDS.length ? BANDS[bi + 1][2] : 24;
    f.plano.autoFim = media(f.base.map(i => plano.faixa(i.gi, bi)?.autoFim ?? NaN)) ?? NaN;
    f.real.autoFim = autoEm ? media(f.comSoc.filter(i => pega(i).socFim !== null).map(i =>
      autoEm(i.gi, pega(i).estado === 'parcial' ? i.ate / 60 : fimH, pega(i).socFim))) ?? NaN : NaN;
    return {estado: estadoDe(itens, pega), real: f.real, plano: f.plano};
  });

  const planoTotal = gi => {
    const c = plano.socCurva ? plano.socCurva(gi, 0, 1440) : {min: NaN, fim: NaN};
    const t = {soc: plano.socDia(gi), socMin: c.min, socFim: c.fim};
    for (const c of CAMPOS) t[c] = BANDS.reduce((a, _, bi) => a + (plano.faixa(gi, bi)?.[c] ?? NaN), 0);
    return t;
  };
  const tot = juntar(itens, i => i.r.total, planoTotal);
  return {
    faixas,
    total: {estado: estadoDe(itens, i => i.r.total), real: tot.real, plano: tot.plano},
    grupos: [...new Set((com.length ? com : itens).map(i => i.gi))].sort(),
    diasComDado: com.length,
    diasComSoc: com.filter(i => i.r.total.soc !== null).length,
  };
}

/* ---------- curvas de SOC ---------- */

// curvas = {socHora[gi][25]} do estimado. As duas séries são sempre um dia, de 00:00 a 24:00, em
// pontos [minuto, %]. Mês e ano: o DIA MÉDIO do período (a média por dia do grupo do mês é uma
// reta se desenhada dia a dia).
export function seriesSoc(modo, ancora, dias, curvas, GROUPS) {
  const num = v => (Number.isFinite(v) ? v : null);
  const daHora = gis => Array.from({length: 25}, (_, h) => [h * 60, num(media(gis.map(gi => curvas.socHora[gi][h])))]);
  // grid: kWh por hora, marcado no meio da hora
  const gridDaHora = gis => (curvas && curvas.gridHora && gis.length
    ? Array.from({length: 24}, (_, h) => [h * 60 + 30, num(media(gis.map(gi => curvas.gridHora[gi][h])))]) : []);
  const gridMedido = lista => Array.from({length: 24}, (_, h) => {
    const v = lista.filter(d => d.slots[2 * h] && d.slots[2 * h + 1]).map(d => d.slots[2 * h][0] + d.slots[2 * h + 1][0]);
    return [h * 60 + 30, num(media(v))];
  }).filter(p => p[1] !== null);
  if (modo === 'dia') {
    const gi = grupoDaData(ancora, GROUPS);
    return {estimado: curvas ? daHora([gi]) : [], real: (dias[0] && dias[0].soc) || [],
      gridEstimado: gridDaHora([gi]), gridReal: gridMedido(dias)};
  }
  // os mesmos dias da tabela: encerrados (o em andamento só se não houver outro)
  const comDado = dias.filter(d => d.slots.some(Boolean));
  const fechados = comDado.filter(d => d.ate_min >= 1440);
  const usados = fechados.length ? fechados : comDado;
  const comSoc = usados.filter(d => d.slots.some(x => x && x[5] !== null));
  const base = comSoc.length ? comSoc : (usados.length ? usados : dias);
  return {
    estimado: curvas && base.length ? daHora(base.map(d => grupoDaData(d.date, GROUPS))) : [],
    real: comSoc.length ? Array.from({length: 48}, (_, k) =>
      [k * 30 + 15, media(comSoc.map(d => d.slots[k]?.[5]).filter(v => v !== null && v !== undefined))]) : [],
    gridEstimado: gridDaHora((usados.length ? usados : dias).map(d => grupoDaData(d.date, GROUPS))),
    gridReal: gridMedido(usados),
  };
}

// Valor de uma curva [[x, y]] no ponto x (interpolação linear); null fora dela ou num buraco > maxVao.
export function valorEm(pontos, x, maxVao = Infinity) {
  for (let i = 0; i < pontos.length; i++) {
    const [x1, y1] = pontos[i];
    if (x1 === x) return y1;
    if (x1 > x) {
      if (!i) return null;
      const [x0, y0] = pontos[i - 1];
      if (x1 - x0 > maxVao || y0 === null || y1 === null) return null;
      return y0 + (y1 - y0) * (x - x0) / (x1 - x0);
    }
  }
  return null;
}

// Média móvel centrada (só para desenhar): o SOC anda de 1 em 1 % e faz degraus. A janela encolhe
// junto às pontas e aos buracos, para não puxar a linha para um lado.
export function suavizar(pontos, meiaJanela) {
  const perto = (i, j) => pontos[j] && pontos[j][1] !== null && Math.abs(pontos[j][0] - pontos[i][0]) <= meiaJanela;
  return pontos.map(([x, y], i) => {
    if (y === null) return [x, y];
    let n = 0;
    while (perto(i, i - n - 1) && perto(i, i + n + 1)) n++;
    let soma = 0;
    for (let j = i - n; j <= i + n; j++) soma += pontos[j][1];
    return [x, soma / (2 * n + 1)];
  });
}

// A média histórica anda junto com o calendário até 31/12/2026; de 2027 em diante a base é 2026.
export function periodoBase(hoje) {
  return hoje >= '2027-01-01' ? {from: '2026-01-01', to: '2026-12-31'} : null;
}

// Grupo cuja cor vai na linha do estimado; no ano (mistura dos grupos) não há um só.
export function grupoDoEstimado(modo, ancora, GROUPS) {
  return modo === 'ano' ? null : GROUPS[grupoDaData(ancora, GROUPS)][0];
}

// Faixa do eixo do grid: do menor ao maior valor do período mostrado, com folga de 10% da amplitude
// dos dois lados (o mínimo pode ficar pouco abaixo de zero, para a linha não grudar no eixo).
export function faixaEixo(series) {
  const v = series.flat().map(p => p[1]).filter(Number.isFinite);
  if (!v.length) return {min: 0, max: 1};
  const lo = Math.min(...v), hi = Math.max(...v), folga = (hi - lo) * 0.1 || 0.1;
  const arred = x => Math.round(x * 100) / 100;
  return {min: arred(lo - folga), max: arred(hi + folga)};
}

/* Aba Contas EDP: todos os meses 'AAAA-MM' de `inicio` até `fim`, do mais novo para o mais antigo. */
export function mesesAte(inicio, fim) {
  const n = ym => Number(ym.slice(0, 4)) * 12 + Number(ym.slice(5, 7)) - 1;
  const meses = [];
  for (let m = n(fim); m >= n(inicio); m--) meses.push(`${Math.floor(m / 12)}-${String(m % 12 + 1).padStart(2, '0')}`);
  return meses;
}

/* Aba Contas EDP: confere os kWh de cada fatura. Devolve, por referência, {saldo, cobrado, credito}:
 * quanto o valor da conta está acima (+) ou abaixo (−) do esperado; null = bate ou não há como conferir.
 *   saldo   = crédito do mês anterior
 *   cobrado = consumido − compensado
 *   crédito = saldo + injetado − compensado − expirado   (saldo ausente: o crédito do mês anterior)
 * Diferença de até TOLERANCIA_KWH é o arredondamento do saldo pela própria EDP, não erro. */
export const TOLERANCIA_KWH = 1;

/* Crédito com que a conta do mês anterior a `ref` terminou, ou null (sem a conta ou sem o dado). */
export function creditoAnterior(porMes, ref) {
  const mes = mesesAte(`${Number(ref.slice(0, 4)) - 1}${ref.slice(4)}`, ref)[1];
  const v = porMes.get(mes)?.saldo_creditos_kwh;
  return v === null || v === undefined || !isFinite(Number(v)) ? null : Number(v);
}
export function errosDasContas(contas) {
  const n = v => (v === null || v === undefined || !isFinite(Number(v)) ? null : Number(v));
  const porMes = new Map(contas.map(c => [c.referencia, c]));
  const dif = (real, esperado) => (real === null || esperado === null || Math.abs(real - esperado) <= TOLERANCIA_KWH ? null : real - esperado);
  return new Map(contas.map(c => {
    const saldo = n(c.saldo_anterior_kwh), credAnt = creditoAnterior(porMes, c.referencia);
    const base = saldo ?? credAnt, inj = n(c.injetado_mes_kwh), comp = n(c.compensado_kwh), cons = n(c.consumo_kwh);
    return [c.referencia, {
      saldo: dif(saldo, credAnt),
      cobrado: dif(n(c.faturado_kwh), cons === null || comp === null ? null : cons - comp),
      credito: dif(n(c.saldo_creditos_kwh), base === null || inj === null || comp === null ? null : base + inj - comp - (n(c.creditos_expirados_kwh) ?? 0)),
    }];
  }));
}

/* ---------- card "Agora": valores ao vivo do HA ---------- */
// Entidades da instância (hardcode, como BACKUP_ENTITIES no const.py). Potências em W.
export const AGORA = {
  soc: 'sensor.batteries_state_of_capacity',
  bateria: 'sensor.batteries_charge_discharge_power',   // + carrega, − descarrega
  inversor: 'sensor.inverter_active_power',             // saída CA do inversor
  solar: 'sensor.inverter_input_power',                 // geração dos painéis (CC)
  rede: 'sensor.pwm_grid_power_signed',                 // + importa, − exporta
};

const leitura = (states, id) => {
  const s = states?.[id]?.state;
  return s === undefined || s === null || s === '' || !Number.isFinite(Number(s)) ? null : Number(s);
};

// states = hass.states. null = sem leitura. A casa não sai daqui: ver casaPareada.
export function valoresAgora(states) {
  const num = id => leitura(states, id);
  const rede = num(AGORA.rede);
  return {
    soc: num(AGORA.soc),
    exportando: rede === null ? null : Math.max(0, -rede),
    importando: rede === null ? null : Math.max(0, rede),
    solar: num(AGORA.solar),
    bateria: num(AGORA.bateria),
  };
}

// Casa = saída do inversor + rede com sinal, mas o inversor é lido a cada ~30 s e a rede a cada ~6 s:
// somar as leituras correntes mistura instantes (nuvem passando -> consumo falso). Nunca se usa rede
// anterior à leitura do inversor. Com ele sem mudar, a rede usada é a de CASA_ATRASO_MS atrás; se ela
// difere em mais de CASA_SALTO_W da rede já confirmada (a de CASA_ESPERA_MS atrás, quando uma mudança do
// inversor já teria chegado), espera a confirmação.
export const CASA_ATRASO_MS = 15000;
export const CASA_ESPERA_MS = 35000;
export const CASA_SALTO_W = 500;
const CASA_BURACO_MS = 10000;   // sem amostrar por mais que isso (aba suspensa): o histórico não vale

// Devolve (states, relógio do navegador em ms) -> W | null. Chamar a cada poucos segundos. Os instantes
// comparados são os `last_updated` do HA; o relógio do navegador só serve para achar buraco.
// `.semear(lista)` junta o histórico recente da rede (resposta de `history/history_during_period`,
// [{s, lu em segundos}]) para haver valor logo ao abrir ou voltar à tela.
export function casaPareada() {
  let amostras = [], visto = null;
  const casa = (states, relogio) => {
    if (visto !== null && relogio - visto > CASA_BURACO_MS) amostras = [];
    visto = relogio;
    const eRede = states?.[AGORA.rede], eInv = states?.[AGORA.inversor];
    const tRede = Date.parse(eRede?.last_updated), tInv = Date.parse(eInv?.last_updated);
    if (!Number.isFinite(tRede) || !Number.isFinite(tInv)) return null;
    if (!amostras.length || tRede > amostras[amostras.length - 1].t) amostras.push({t: tRede, v: leitura(states, AGORA.rede)});
    const corte = tRede - CASA_ESPERA_MS;     // tRede ~ agora no relógio do HA
    while (amostras.length > 1 && amostras[1].t <= corte) amostras.shift();
    const redeEm = alvo => { let v = null; for (const a of amostras) if (a.t <= alvo) v = a.v; return v; };
    const firme = redeEm(Math.max(tInv, corte)), nova = redeEm(Math.max(tInv, tRede - CASA_ATRASO_MS));
    const rede = firme !== null && nova !== null && Math.abs(nova - firme) <= CASA_SALTO_W ? nova : firme;
    const inversor = leitura(states, AGORA.inversor);
    return rede === null || inversor === null ? null : Math.max(0, inversor + rede);
  };
  casa.semear = lista => {
    const antigas = (lista || []).map(h => ({t: Math.round(h.lu * 1000), v: leitura({x: {state: h.s}}, 'x')}))
      .filter(a => Number.isFinite(a.t));
    amostras = [...antigas, ...amostras].sort((a, b) => a.t - b.t);
  };
  return casa;
}
