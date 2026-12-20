import test from 'node:test';
import assert from 'node:assert/strict';
import { simulate, BANDS, GROUPS } from '../../custom_components/energy_analytics/www/planner_sim.js';
import { criarDados, regras } from './fixture_sintetica.mjs';

const soma = (a) => a.reduce((x, y) => x + y, 0);

test('exporta BANDS (7 faixas) e GROUPS (3 grupos)', () => {
  assert.equal(BANDS.length, 7);
  assert.equal(GROUPS.length, 3);
});

test('SOC sempre entre socMin e 100%', () => {
  const r = simulate(criarDados(), regras());
  assert.ok(!r.invalid);
  assert.ok(r.minSoc >= 5 - 1e-6, `minSoc=${r.minSoc}`);
  assert.ok(r.minSoc <= 100);
  assert.ok(r.socEnd <= 100 + 1e-6);
});

test('consumo da casa (soma das faixas) igual ao calculado da entrada', () => {
  const D = criarDados();
  const R = regras();
  const r = simulate(D, R);
  let esperado = 0;
  for (const v of D.h) esperado += Math.max(0, v[0] - v[1] + R.etaInv * (v[2] + v[4] - v[3]));
  // T[g][faixa][1] = casa ponderada; as faixas cobrem cada hora com peso total 1
  let obtido = 0;
  for (const g of r.T) for (const t of g) obtido += t[1];
  assert.ok(Math.abs(obtido - esperado) < 1e-6, `${obtido} vs ${esperado}`);
});

test('balanço rede-injetado difere da entrada só pelas perdas (<5% da energia ciclada)', () => {
  const D = criarDados();
  const R = regras();
  const r = simulate(D, R);
  const netIn = soma(D.h.map((v) => v[0] - v[1]));
  let netSim = 0;
  for (const g of r.T) for (const t of g) netSim += t[0] - t[3];
  const dif = netSim - netIn;
  const armazenado = R.etaInv * ((r.socEnd - R.socMax * 100) / 100) * R.cap;
  const ciclada = R.etaInv * r.chg;
  assert.ok(ciclada > 1, 'a bateria precisa ciclar');
  assert.ok(Math.abs(dif - armazenado) < 0.05 * ciclada, `dif=${dif} armazenado=${armazenado} ciclada=${ciclada}`);
});

test('com dStart 23 a descarga antes das 23 h é zero (exceto o excedente acima da SOC meta)', () => {
  const D = criarDados();
  const R = regras({ dStart: 23 });
  const r = simulate(D, R);
  const r18 = simulate(D, regras({ dStart: 18 }));
  // controle: com dStart 18 há descarga das 19 às 22 h
  for (let h = 19; h <= 22; h++) assert.ok(r18.disByHour[h] > 0, `controle hora ${h}`);
  // dStart 23: nenhuma descarga das 19 às 22 h
  for (let h = 19; h <= 22; h++) assert.equal(r.disByHour[h], 0, `hora ${h}`);
  // entre o nascer do sol e 23 h só pode sair o que passou da meta (topo até 100%): <= (100-meta)% da capacidade por dia
  let diurna = 0;
  for (let h = 6; h < 23; h++) diurna += r.disByHour[h];
  const teto = D.n * ((100 - R.socMax * 100) / 100) * R.cap / Math.sqrt(R.etaBat);
  assert.ok(diurna <= teto + 1e-6, `${diurna} > ${teto}`);
});

test('cost null => rsC e rsB null, fixed null, sem exceção', () => {
  const r = simulate(criarDados({ comCusto: false }), regras());
  assert.equal(r.rsC, null);
  assert.equal(r.rsB, null);
  assert.equal(r.fixed, null);
  assert.equal(r.dec, null);
  assert.ok(r.T.length === 3);
});

test('cost presente => rsC/rsB com 3 grupos', () => {
  const r = simulate(criarDados(), regras());
  assert.equal(r.rsC.length, 3);
  assert.equal(r.rsB.length, 3);
  assert.ok(r.rsC.every(Number.isFinite));
});

test('SOC mínimo >= SOC meta => invalid, sem NaN nem laço', () => {
  const r = simulate(criarDados(), regras({ socMin: 0.95, socMax: 0.95 }));
  assert.equal(r.invalid, true);
  assert.equal(typeof r.motivo, 'string');
  assert.match(r.motivo, /SOC meta/);
  const r2 = simulate(criarDados(), regras({ socMin: 0.97, socMax: 0.95 }));
  assert.equal(r2.invalid, true);
});

function caminhosNaN(x, caminho = 'r', out = []) {
  if (typeof x === 'number') { if (Number.isNaN(x)) out.push(caminho); }
  else if (x && typeof x === 'object') for (const k of Object.keys(x)) caminhosNaN(x[k], `${caminho}.${k}`, out);
  return out;
}

// Grupos tarifarios sem nenhum dia na janela (days[g] = 0) dao NaN por divisao 0/0 de proposito
// (a UI mostra "—"); isso nao e' o caso testado aqui.
const naoVaziosComNaN = (r) => caminhosNaN(r).filter((p) => {
  const m = p.match(/^r\.(?:T|auto|rsC|rsB|sunSoc|days)\.(\d)/);
  return !(m && r.days[Number(m[1])] === 0);
});

test('mês sem geração solar (tot = 0) não produz NaN nos grupos com dados', () => {
  const D = criarDados();
  // 60 dias a partir de 2026-03-01: março (dias 0-30) com sol, abril (dias 31-59) sem nenhuma geração
  for (let i = 31; i < D.n; i++) for (let h = 0; h < 24; h++) D.h[i * 24 + h][2] = 0;
  const r = simulate(D, regras());
  assert.ok(!r.invalid);
  assert.deepEqual(naoVaziosComNaN(r), []);
  assert.ok(r.sr[4] === 0 && r.sr[3] > 0, `sr mar=${r.sr[3]} abr=${r.sr[4]}`);
});

test('todos os meses sem solar também não produzem NaN nos grupos com dados', () => {
  const D = criarDados();
  for (const v of D.h) v[2] = 0;
  const r = simulate(D, regras());
  assert.deepEqual(naoVaziosComNaN(r), []);
});

test('gridHora reparte por hora o mesmo grid da tabela', () => {
  const r = simulate(criarDados(), regras());
  r.gridHora.forEach((horas, gi) => {
    assert.equal(horas.length, 24);
    const faixas = r.T[gi].reduce((a, t) => a + t[0], 0) / (r.days[gi] || 1);
    assert.ok(Math.abs(horas.reduce((a, b) => a + b, 0) - faixas) < 1e-9);
  });
});
