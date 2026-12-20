// Resumo do dia REAL por faixa horária, a partir do payload de planner_day:
// {date, ate_min, slots: [48 x (null | [rede, injetado, solar, carga, descarga, soc|null])]}.
// Slots de 30 min: toda fronteira de faixa (16:30, 17:30, ...) cai numa fronteira de slot.
// BANDS e GROUPS vêm de planner_sim.js por parâmetro (um import estático perderia o ?v= do cache).

export function grupoDaData(iso, GROUPS) {
  const mes = Number(iso.slice(5, 7));
  return GROUPS.findIndex(g => g[3].includes(mes));
}

function somar(slots, ini, fim, ateMin, etaInv) {
  if (ateMin <= ini * 30) return {estado: 'futuro', g: null, casa: null, s: null, x: null, soc: null};
  const r = {estado: ateMin >= fim * 30 ? 'completo' : 'parcial', g: 0, casa: 0, s: 0, x: 0, soc: null};
  let soma = 0, n = 0;
  for (let k = ini; k < fim; k++) {
    if (!slots[k]) continue;
    const [g, x, s, c, b, soc] = slots[k];
    r.g += g; r.x += x; r.s += s;
    r.casa += Math.max(0, g - x + etaInv * (s + b - c));   // mesma conta da casa no simulate()
    if (soc !== null) { soma += soc; n++; }
  }
  if (n) r.soc = soma / n;
  return r;
}

export function resumoDoDia(dia, etaInv, BANDS) {
  const ate = dia.ate_min;
  const faixas = BANDS.map((b, i) => somar(dia.slots, b[2] * 2, i + 1 < BANDS.length ? BANDS[i + 1][2] * 2 : 48, ate, etaInv));
  return {faixas, total: somar(dia.slots, 0, 48, ate, etaInv)};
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
