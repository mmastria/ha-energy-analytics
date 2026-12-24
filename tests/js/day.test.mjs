import test from 'node:test';
import assert from 'node:assert/strict';
import { resumoDoDia, socNaCurva, grupoDaData, celula, meiasHorasSemDado, intervalo, passo, resumoDoPeriodo, seriesSoc, valorEm, suavizar, periodoBase, grupoDoEstimado, faixaEixo, mesesAte, errosDasContas, creditoAnterior, valoresAgora, casaPareada, AGORA } from '../../custom_components/energy_analytics/www/planner_day.js';
import { simulate, BANDS, GROUPS } from '../../custom_components/energy_analytics/www/planner_sim.js';
import { criarDados, regras } from './fixture_sintetica.mjs';

const perto = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);
// slot de 30 min: [rede, injetado, solar, carga, descarga, soc]
const dia = (ateMin, fn) => ({
  date: '2026-12-19', ate_min: ateMin,
  slots: Array.from({ length: 48 }, (_, k) => (k * 30 < ateMin ? fn(k) : null)),
});

test('grupo do dia vem do mês da data', () => {
  assert.equal(grupoDaData('2026-12-19', GROUPS), 0);   // alto
  assert.equal(grupoDaData('2026-07-01', GROUPS), 1);   // médio
  assert.equal(grupoDaData('2026-04-30', GROUPS), 2);   // baixo
});

test('faixas somam os slots de 30 min, inclusive as que começam na meia hora', () => {
  const r = resumoDoDia(dia(1440, () => [1, 0, 0, 0, 0, 50]), 0.9, BANDS);
  assert.deepEqual(r.faixas.map(f => f.g), [18, 6, 9, 2, 6, 2, 5]);   // nº de meias horas por faixa
  assert.ok(r.faixas.every(f => f.estado === 'completo'));
  perto(r.total.g, 48);
  perto(r.total.soc, 50);
});

test('casa real = rede - injetado + eficiência x (solar + descarga - carga), nunca negativa', () => {
  const r = resumoDoDia(dia(60, k => (k === 0 ? [2, 1, 4, 1, 0, 80] : [0, 5, 0, 0, 0, 90])), 0.9, BANDS);
  perto(r.faixas[0].casa, 2 - 1 + 0.9 * (4 - 1));   // o 2º slot daria negativo: conta 0
  perto(r.faixas[0].soc, 85);
});

test('faixa em andamento é parcial e faixa que não começou é futura', () => {
  const r = resumoDoDia(dia(600, () => [1, 0, 0, 0, 0, 40]), 0.9, BANDS);   // dados até 10:00
  assert.deepEqual(r.faixas.map(f => f.estado), ['completo', 'parcial', 'futuro', 'futuro', 'futuro', 'futuro', 'futuro']);
  perto(r.faixas[1].g, 2);
  assert.equal(r.faixas[2].g, null);
  assert.equal(r.faixas[2].soc, null);
  perto(r.total.g, 20);
  assert.equal(r.total.estado, 'parcial');
});

test('sem SOC registrado a faixa fica sem SOC, sem virar zero', () => {
  const r = resumoDoDia(dia(1440, () => [1, 0, 0, 0, 0, null]), 0.9, BANDS);
  assert.equal(r.faixas[0].soc, null);
  assert.equal(r.total.soc, null);
});

test('simulate expõe a mesma conta de autonomia da tabela para um SOC qualquer', () => {
  const r = simulate(criarDados(), regras());
  r.auto.forEach((linhas, gi) => linhas.forEach((a, bi) => {
    if (Number.isFinite(a.soc)) perto(r.autonomia(gi, bi, a.soc), a.h);
  }));
  const gi = r.days.findIndex(n => n > 0);
  perto(r.autonomia(gi, 0, 5), 0);                      // no SOC mínimo não há autonomia
  assert.ok(r.autonomia(gi, 0, 90) > r.autonomia(gi, 0, 40));
});

const um = x => x.toFixed(1).replace('.', ',');

test('célula mostra o real e, entre parênteses, o estimado, como na tabela Estatística', () => {
  assert.equal(celula('alto grid', 8, 9.64, um), '<td class="alto grid">8,0<small>(9,6)</small></td>');
});

test('célula sem real ou sem estimado mostra travessão, e real zerado fica apagado', () => {
  assert.equal(celula('alto', null, 2, um), '<td class="alto">—<small>(2,0)</small></td>');
  assert.equal(celula('alto', 3, NaN, um), '<td class="alto">3,0<small>(—)</small></td>');
  assert.equal(celula('alto', 0.01, 2, um), '<td class="alto z">0,0<small>(2,0)</small></td>');
});

test('conta as meias horas sem dado dentro do trecho já decorrido', () => {
  const d = dia(600, k => (k === 3 || k === 4 ? null : [1, 0, 0, 0, 0, 50]));
  assert.equal(meiasHorasSemDado(d), 2);
});

/* ---------- dia / mês / ano ---------- */

test('intervalo do dia, do mês e do ano, cortado em hoje e na data mínima', () => {
  assert.deepEqual(intervalo('dia', '2026-12-05', '2026-12-19', '2024-01-01'), {ini: '2026-12-05', fim: '2026-12-05', rotulo: '05/12/2026'});
  assert.deepEqual(intervalo('mes', '2026-12-05', '2026-12-19', '2024-01-01'), {ini: '2026-12-01', fim: '2026-12-19', rotulo: 'dezembro/2026'});
  assert.deepEqual(intervalo('mes', '2026-02-10', '2026-12-19', '2024-01-01'), {ini: '2026-02-01', fim: '2026-02-28', rotulo: 'fevereiro/2026'});
  assert.deepEqual(intervalo('ano', '2024-07-01', '2026-12-19', '2024-03-15'), {ini: '2024-03-15', fim: '2024-12-31', rotulo: '2024'});
});

test('passo anda um dia, um mês ou um ano sem estourar o fim do mês', () => {
  assert.equal(passo('dia', '2026-03-01', -1), '2026-02-28');
  assert.equal(passo('mes', '2026-01-31', 1), '2026-02-28');
  assert.equal(passo('mes', '2026-01-15', -1), '2025-12-15');
  assert.equal(passo('ano', '2024-02-29', 1), '2025-02-28');
});

const PLANO = {
  faixa: (gi) => ({g: gi + 1, casa: 2, s: 3, x: 4, soc: (gi + 1) * 10, auto: gi + 5}),
  socDia: (gi) => (gi + 1) * 10,
};
const autoReal = (gi, bi, soc) => soc / 10;
const diaDe = (date, ate_min, v) => ({...dia(ate_min, () => v), date});

test('período de um dia repete o resumo do dia e usa a média do grupo como estimado', () => {
  const d = diaDe('2026-12-19', 600, [1, 0, 0, 0, 0, 50]);
  const r = resumoDoPeriodo([d], 1, BANDS, GROUPS, PLANO, autoReal);
  assert.deepEqual(r.faixas.map(f => f.estado), resumoDoDia(d, 1, BANDS).faixas.map(f => f.estado));
  assert.equal(r.faixas[0].real.g, 18);
  assert.equal(r.faixas[0].plano.g, 1);          // grupo alto (dezembro)
  assert.equal(r.faixas[6].real.g, null);        // faixa futura
  assert.equal(r.faixas[6].plano.g, 1);          // mas o estimado aparece
  assert.equal(r.total.plano.g, 7);
  assert.equal(r.total.real.soc, 50);
  assert.equal(r.faixas[0].real.auto, 5);
  assert.deepEqual(r.grupos, [0]);
  assert.equal(r.diasComDado, 1);
});

test('período com meses de grupos diferentes soma o estimado dia a dia', () => {
  const dias = [diaDe('2026-12-01', 1440, [1, 0, 0, 0, 0, 40]), diaDe('2026-03-01', 1440, [2, 0, 0, 0, 0, 60])];
  const r = resumoDoPeriodo(dias, 1, BANDS, GROUPS, PLANO, autoReal);
  assert.equal(r.total.real.g, 48 + 96);
  assert.equal(r.total.plano.g, 7 * 1 + 7 * 2);
  assert.equal(r.total.real.soc, 50);
  assert.equal(r.total.plano.soc, 15);           // média de 10 (alto) e 20 (médio)
  assert.deepEqual(r.grupos, [0, 1]);
});

test('o estimado só conta os dias que têm dado na faixa, e o SOC só os dias com SOC', () => {
  const dias = [diaDe('2026-12-01', 1440, [1, 0, 0, 0, 0, null]), diaDe('2026-12-02', 540, [1, 0, 0, 0, 0, 80]),
    {date: '2026-12-03', ate_min: 0, slots: Array(48).fill(null)}];
  const r = resumoDoPeriodo(dias, 1, BANDS, GROUPS, PLANO, autoReal);
  assert.equal(r.faixas[0].plano.g, 2);          // dois dias com dado na madrugada
  assert.equal(r.faixas[6].plano.g, 1);          // só o primeiro chegou à noite
  assert.equal(r.total.plano.g, 14);
  assert.equal(r.diasComDado, 2);
  assert.equal(r.diasComSoc, 1);
});

test('sem estimado para o grupo de um dos dias, o total estimado fica vazio', () => {
  const semMedio = {faixa: (gi, bi) => (gi === 1 ? null : PLANO.faixa(gi, bi)), socDia: PLANO.socDia};
  const dias = [diaDe('2026-12-01', 1440, [1, 0, 0, 0, 0, 40]), diaDe('2026-03-01', 1440, [1, 0, 0, 0, 0, 40])];
  assert.ok(Number.isNaN(resumoDoPeriodo(dias, 1, BANDS, GROUPS, semMedio, autoReal).total.plano.g));
});

const socHora = [0, 1, 2].map(gi => Array.from({length: 25}, (_, h) => gi * 10 + h));

test('curva do dia: estimado de hora em hora e real nos pontos medidos', () => {
  const s = seriesSoc('dia', '2026-12-19', [{date: '2026-12-19', slots: [], soc: [[2.5, 50], [7.5, 51]]}], {socHora, socDia: PLANO.socDia}, GROUPS);
  assert.equal(s.estimado.length, 25);
  assert.deepEqual(s.estimado[1], [60, 1]);
  assert.deepEqual(s.estimado[24], [1440, 24]);
  assert.deepEqual(s.real, [[2.5, 50], [7.5, 51]]);
});

test('mês e ano mostram o dia médio: estimado de 00:00 a 24:00 e real por meia hora', () => {
  const dias = [diaDe('2026-12-01', 1440, [0, 0, 0, 0, 0, 40]), diaDe('2026-12-02', 1440, [0, 0, 0, 0, 0, 60]),
    diaDe('2026-12-03', 600, [0, 0, 0, 0, 0, 99])];
  const s = seriesSoc('mes', '2026-12-19', dias, {socHora, socDia: PLANO.socDia}, GROUPS);
  assert.equal(s.estimado.length, 25);
  assert.deepEqual(s.estimado[5], [300, 5]);
  assert.equal(s.real.length, 48);
  assert.deepEqual(s.real[0], [15, 50]);          // o dia em andamento fica fora
  assert.deepEqual(s.real[47], [1425, 50]);
});

test('no ano o estimado pesa cada grupo pelos dias que têm SOC', () => {
  const dias = [diaDe('2026-12-01', 1440, [0, 0, 0, 0, 0, 60]), diaDe('2026-11-20', 1440, [0, 0, 0, 0, 0, 80]),
    diaDe('2026-03-01', 1440, [0, 0, 0, 0, 0, null])];
  const s = seriesSoc('ano', '2026-12-19', dias, {socHora, socDia: PLANO.socDia}, GROUPS);
  assert.deepEqual(s.estimado[1], [60, 11]);      // média de alto (1) e baixo (21); médio sem SOC
  assert.deepEqual(s.real[0], [15, 70]);
});

test('valorEm interpola dentro da curva e devolve null fora dela', () => {
  const p = [[0, 10], [60, 20]];
  assert.equal(valorEm(p, 30), 15);
  assert.equal(valorEm(p, 60), 20);
  assert.equal(valorEm(p, 90), null);
  assert.equal(valorEm([[2.5, 10], [300, 20]], 150, 30), null);   // buraco maior que o permitido
});

test('simulate expõe o SOC médio por hora, coerente com o SOC da tabela', () => {
  const r = simulate(criarDados(), regras());
  r.socHora.forEach((curva, gi) => {
    assert.equal(curva.length, 25);
    if (!r.days[gi]) return;
    const daTabela = r.T[gi].reduce((a, t) => a + t[4], 0) / r.days[gi];
    const daCurva = curva.slice(0, 24).reduce((a, v, h) => a + (v + curva[h + 1]) / 2, 0);
    assert.ok(Math.abs(daTabela - daCurva) < 1e-6, `${gi}: ${daTabela} != ${daCurva}`);
  });
});

test('suavizar tira os degraus de 1% sem mexer nas pontas nem atravessar buracos', () => {
  const p = [[0, 50], [5, 50], [10, 51], [15, 51], [20, 52], [300, 90]];
  const s = suavizar(p, 10);
  assert.deepEqual(s.map(q => q[0]), p.map(q => q[0]));
  assert.equal(s[0][1], 50);
  perto(s[2][1], (50 + 50 + 51 + 51 + 52) / 5);
  assert.equal(s[4][1], 52);      // vizinho do buraco: não mistura com o ponto distante
  assert.equal(s[5][1], 90);
  assert.deepEqual(suavizar([[30, 1], [90, null]], 10), [[30, 1], [90, null]]);
});

test('mês e ano mostram a média por dia, real e estimada, sem o dia em andamento', () => {
  const dias = [diaDe('2026-12-01', 1440, [1, 0, 0, 0, 0, 40]), diaDe('2026-03-01', 1440, [2, 0, 0, 0, 0, 60]),
    diaDe('2026-03-02', 600, [9, 0, 0, 0, 0, 10])];
  const r = resumoDoPeriodo(dias, 1, BANDS, GROUPS, PLANO, autoReal, {media: true});
  assert.equal(r.total.real.g, (48 + 96) / 2);
  assert.equal(r.total.plano.g, (7 * 1 + 7 * 2) / 2);
  assert.equal(r.faixas[0].real.g, (18 + 36) / 2);
  assert.equal(r.total.real.soc, 50);
  assert.equal(r.total.estado, 'completo');
  assert.equal(r.diasComDado, 2);
});

test('mês que só tem o dia de hoje mostra o que há dele', () => {
  const r = resumoDoPeriodo([diaDe('2026-12-01', 600, [1, 0, 0, 0, 0, 40])], 1, BANDS, GROUPS, PLANO, autoReal, {media: true});
  assert.equal(r.total.real.g, 20);
  assert.equal(r.total.estado, 'parcial');
});

test('a base histórica para de andar em 2027 e fica sendo 2026', () => {
  assert.equal(periodoBase('2026-12-31'), null);
  assert.deepEqual(periodoBase('2027-01-01'), {from: '2026-01-01', to: '2026-12-31'});
  assert.deepEqual(periodoBase('2028-06-15'), {from: '2026-01-01', to: '2026-12-31'});
});

test('a cor do estimado segue o grupo do mês no dia e no mês; no ano não há grupo', () => {
  assert.equal(grupoDoEstimado('dia', '2026-12-20', GROUPS), 'alto');
  assert.equal(grupoDoEstimado('mes', '2026-07-01', GROUPS), 'medio');
  assert.equal(grupoDoEstimado('mes', '2026-10-31', GROUPS), 'baixo');
  assert.equal(grupoDoEstimado('ano', '2026-12-20', GROUPS), null);
});

test('grid por hora: estimado do grupo e real somando as duas meias horas', () => {
  const gridHora = [0, 1, 2].map(gi => Array.from({length: 24}, (_, h) => gi + h / 100));
  const hoje = diaDe('2026-12-02', 90, [1, 0, 0, 0, 0, 40]);
  const s = seriesSoc('dia', '2026-12-02', [hoje], {socHora, gridHora}, GROUPS);
  assert.equal(s.gridEstimado.length, 24);
  assert.deepEqual(s.gridEstimado[5], [330, 0.05]);
  assert.deepEqual(s.gridReal, [[30, 2]]);                 // a hora incompleta fica fora
  const m = seriesSoc('mes', '2026-12-19', [diaDe('2026-12-01', 1440, [1, 0, 0, 0, 0, 40]),
    diaDe('2026-12-02', 1440, [2, 0, 0, 0, 0, 40])], {socHora, gridHora}, GROUPS);
  assert.equal(m.gridReal.length, 24);
  assert.deepEqual(m.gridReal[0], [30, 3]);                // média de 2 e 4 kWh
});

test('o eixo do grid vai do mínimo ao máximo do período, com folga pequena', () => {
  assert.deepEqual(faixaEixo([[[0, 1], [60, 3]], [[0, 2]]]), {min: 0.8, max: 3.2});
  assert.deepEqual(faixaEixo([[[0, 0], [60, 2]]]), {min: -0.2, max: 2.2});   // zero não gruda no eixo
  assert.deepEqual(faixaEixo([[[0, 1.5], [60, 1.5]]]), {min: 1.4, max: 1.6});
  assert.deepEqual(faixaEixo([[]]), {min: 0, max: 1});
});

test('SOC mínimo e final da faixa: pelos slots, e na faixa em andamento o último lido', () => {
  // SOC cai 1 por slot de 30 min a partir de 80; dados até 10:00 (faixa b em andamento)
  const r = resumoDoDia(dia(600, k => [1, 0, 0, 0, 0, 80 - k]), 1, BANDS);
  assert.equal(r.faixas[0].socMin, 80 - 17);   // a: slots 0..17
  assert.equal(r.faixas[0].socFim, 80 - 17);
  assert.equal(r.faixas[1].socFim, 80 - 19);   // b até 10:00: último slot lido = 19
  assert.equal(r.faixas[2].socMin, null);      // c: futura
  assert.equal(r.total.socMin, 80 - 19);
});

test('com a curva fina do dia, mínimo e final saem das leituras dela', () => {
  const d = dia(1440, () => [1, 0, 0, 0, 0, 50]);
  d.soc = [[100, 40], [300, 30], [530, 35], [560, 90], [700, 95]];
  const r = resumoDoDia(d, 1, BANDS);
  assert.equal(r.faixas[0].socMin, 30);
  assert.equal(r.faixas[0].socFim, 35);
  assert.equal(r.faixas[1].socMin, 90);
  assert.equal(r.faixas[1].socFim, 95);
  assert.equal(r.faixas[0].soc, 50);           // a média (autonomia) continua dos slots
  assert.equal(r.faixas[6].socFim, 50);        // faixa sem leitura fina: fica a dos slots
});

test('socNaCurva: final interpolado na meia hora e mínimo entre as viradas de dentro', () => {
  const c = Array.from({length: 25}, (_, h) => 100 - h * 2);
  const s = socNaCurva(c, 16.5 * 60, 17.5 * 60);
  perto(s.fim, 100 - 35);
  perto(s.min, 100 - 35);
  const v = socNaCurva([...Array(25)].map((_, h) => (h === 6 ? 10 : 50)), 0, 540);
  assert.equal(v.min, 10); assert.equal(v.fim, 50);
});

test('período: SOC mínimo e final reais e estimados por faixa e no total', () => {
  const P = {...PLANO, faixa: gi => ({...PLANO.faixa(gi), socMin: 20, socFim: 30}), socCurva: () => ({min: 15, fim: 60})};
  const dias = [diaDe('2026-12-01', 1440, [1, 0, 0, 0, 0, 40]), diaDe('2026-12-02', 1440, [1, 0, 0, 0, 0, 60])];
  const r = resumoDoPeriodo(dias, 1, BANDS, GROUPS, P, autoReal, {media: true});
  assert.equal(r.faixas[0].real.socMin, 50); assert.equal(r.faixas[0].real.socFim, 50);
  assert.equal(r.faixas[0].plano.socMin, 20); assert.equal(r.faixas[0].plano.socFim, 30);
  assert.equal(r.total.plano.socMin, 15); assert.equal(r.total.plano.socFim, 60);
});

test('autonomia final: no fim da faixa encerrada e, na faixa em andamento, na hora dos dados', () => {
  const chamadas = [];
  const autoEm = (gi, h, soc) => { chamadas.push([h, soc]); return soc / 10; };
  const P = {...PLANO, faixa: gi => ({...PLANO.faixa(gi), autoFim: 7})};
  const r = resumoDoPeriodo([diaDe('2026-12-22', 750, [1, 0, 0, 0, 0, 40])], 1, BANDS, GROUPS, P, autoReal, {autoEm});
  assert.deepEqual(chamadas.slice(0, 3), [[9, 40], [12, 40], [12.5, 40]]);   // a e b encerradas; c às 12:30
  assert.equal(r.faixas[0].real.autoFim, 4);
  assert.equal(r.faixas[0].plano.autoFim, 7);
  assert.ok(Number.isNaN(r.faixas[3].real.autoFim));                        // d: futura
});

test('autonomiaEm no início da faixa é a mesma autonomia de antes', () => {
  const s = simulate(criarDados(), regras({}));
  for (let gi = 0; gi < 3; gi++) if (s.days[gi]) for (let bi = 0; bi < BANDS.length; bi++)
    perto(s.autonomiaEm(gi, BANDS[bi][2], 60), s.autonomia(gi, bi, 60));
});

test('a lista de meses das contas não pula mês e vem do mais novo para o mais antigo', () => {
  assert.deepEqual(mesesAte('2015-11', '2016-02'), ['2016-02', '2016-01', '2015-12', '2015-11']);
  assert.equal(mesesAte('2015-01', '2026-12').length, 144);
});

test('erros das contas: sinal indica a direção e o arredondamento de 1 kWh não conta', () => {
  const conta = (referencia, extra) => ({referencia, consumo_kwh: 400, compensado_kwh: 300, faturado_kwh: 100,
    injetado_mes_kwh: 350, saldo_creditos_kwh: 50, ...extra});
  const e = errosDasContas([
    conta('2025-12'),
    conta('2026-01', {saldo_anterior_kwh: 51, saldo_creditos_kwh: 101}),       // tudo dentro da tolerância
    conta('2026-02', {saldo_anterior_kwh: 81, faturado_kwh: 90, saldo_creditos_kwh: 100}),
    conta('2026-03', {saldo_creditos_kwh: 160}),                                // sem saldo: usa o crédito anterior
    conta('2026-05', {saldo_anterior_kwh: 900, injetado_mes_kwh: null}),        // falta abril: não confere o saldo
  ]);
  assert.deepEqual(e.get('2025-12'), {saldo: null, cobrado: null, credito: null});
  assert.deepEqual(e.get('2026-01'), {saldo: null, cobrado: null, credito: null});
  assert.deepEqual(e.get('2026-02'), {saldo: -20, cobrado: -10, credito: -31});
  assert.deepEqual(e.get('2026-03'), {saldo: null, cobrado: null, credito: 10});
  assert.deepEqual(e.get('2026-05'), {saldo: null, cobrado: null, credito: null});
});

test('crédito do mês anterior atravessa o ano e é null quando não há o dado', () => {
  const porMes = new Map([['2025-12', {saldo_creditos_kwh: 0}], ['2026-01', {saldo_creditos_kwh: null}]]);
  assert.equal(creditoAnterior(porMes, '2026-01'), 0);
  assert.equal(creditoAnterior(porMes, '2026-02'), null);
  assert.equal(creditoAnterior(porMes, '2026-05'), null);
});

test('card Agora: rede separada em exportado e importado pelo sinal', () => {
  const st = o => Object.fromEntries(Object.entries(o).map(([k, v]) => [AGORA[k], {state: String(v)}]));
  assert.deepEqual(valoresAgora(st({soc: 97, bateria: 0, solar: 6000, rede: -4900})),
    {soc: 97, exportando: 4900, importando: 0, solar: 6000, bateria: 0});
  assert.deepEqual(valoresAgora(st({soc: 20, bateria: -500, solar: 0, rede: 300})),
    {soc: 20, exportando: 0, importando: 300, solar: 0, bateria: -500});
});

test('card Agora: sensor indisponível vira null, nunca zero', () => {
  const v = valoresAgora({[AGORA.rede]: {state: 'unavailable'}});
  assert.deepEqual(v, {soc: null, exportando: null, importando: null, solar: null, bateria: null});
  assert.equal(valoresAgora(undefined).soc, null);
  assert.equal(casaPareada()({[AGORA.rede]: {state: 'unavailable'}}, 0), null);
});

// inversor lido a cada 30 s, rede a cada 6 s; `em` e a troca do inversor em segundos
function simular(inv, rede, ate) {
  const casa = casaPareada(), saida = [];
  const vale = (serie, t) => serie.filter(([em]) => em <= t).at(-1);
  const st = ([em, v]) => ({state: String(v), last_updated: new Date(em * 1000).toISOString()});
  for (let t = 0; t <= ate; t += 2) {
    saida.push([t, casa({[AGORA.inversor]: st(vale(inv, t)), [AGORA.rede]: st(vale(rede, t))}, t * 1000)]);
  }
  return saida;
}
const cada6 = (ate, fn) => Array.from({length: Math.floor(ate / 6) + 1}, (_, i) => [i * 6, fn(i * 6) + (i % 2)]);

test('card Agora: nuvem com o inversor atrasado não inventa consumo', () => {
  // casa fixa em 4800 W; o inversor cai de 6000 para 1600 em t=90, mas só é relido em t=114
  const saida = simular([[0, 6000], [114, 1600]], cada6(240, t => (t < 90 ? -1200 : 3200)), 240);
  for (const [t, v] of saida.filter(([t]) => t >= 40)) assert.ok(Math.abs(v - 4800) <= 2, `t=${t}: ${v}`);
});

test('card Agora: inversor estável acompanha a casa com atraso, sem congelar', () => {
  const saida = simular([[0, 6000]], cada6(200, t => (t < 90 ? -5000 : -2000)), 200);
  const em = t => saida.find(s => s[0] === t)[1];
  assert.ok(Math.abs(em(80) - 1000) <= 2);
  assert.ok(Math.abs(em(150) - 4000) <= 2);
});

test('card Agora: sem histórico ainda, ou depois de um buraco, a casa fica sem valor', () => {
  const st = (lu, v) => ({state: String(v), last_updated: new Date(lu).toISOString()});
  const casa = casaPareada();
  const de = (tInv, tRede) => ({[AGORA.inversor]: st(tInv, 1000), [AGORA.rede]: st(tRede, 500)});
  assert.equal(casa(de(0, 100000), 0), null);          // a rede que valia na leitura do inversor não foi vista
  assert.equal(casa(de(100000, 100000), 2000), 1500);  // inversor relido: pareia na hora
  assert.equal(casa(de(100000, 160000), 60000), null); // 58 s sem amostrar: descarta o histórico
});

test('card Agora: variação pequena aparece em 15 s; salto grande espera o inversor', () => {
  const pequena = simular([[0, 6000]], cada6(200, t => (t < 90 ? -5000 : -4700)), 200);
  assert.ok(Math.abs(pequena.find(s => s[0] === 112)[1] - 1300) <= 2);
  const grande = simular([[0, 6000]], cada6(200, t => (t < 90 ? -5000 : -2000)), 200);
  assert.ok(Math.abs(grande.find(s => s[0] === 112)[1] - 1000) <= 2);
  assert.ok(Math.abs(grande.find(s => s[0] === 134)[1] - 4000) <= 2);
});

test('card Agora: o histórico da rede dá valor na primeira abertura, sem pico falso', () => {
  const st = (s, v) => ({state: String(v), last_updated: new Date(s * 1000).toISOString()});
  // inversor lido em 80 (antes da nuvem, em 90) e rede já depois dela
  const states = {[AGORA.inversor]: st(80, 6000), [AGORA.rede]: st(100, 3200)};
  const casa = casaPareada();
  assert.equal(casa(states, 0), null);
  casa.semear([{s: '-1200', lu: 10}, {s: '-1200', lu: 76}, {s: '3200', lu: 92}, {s: '3200', lu: 100}]);
  assert.equal(casa(states, 100), 4800);
  casa.semear(undefined);
  assert.equal(casa(states, 200), 4800);
});
