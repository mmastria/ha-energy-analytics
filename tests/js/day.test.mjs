import test from 'node:test';
import assert from 'node:assert/strict';
import { resumoDoDia, grupoDaData, celula, meiasHorasSemDado } from '../../custom_components/energy_analytics/www/planner_day.js';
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
