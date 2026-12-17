// Fixture sintética e determinística (sem dados reais): 60 dias a partir de 2026-03-01.
// Colunas de h: [rede importada, rede injetada, solar, carga bateria, descarga bateria, backup].
// Sem bateria na entrada (c = b = 0): a simulação parte de uma casa "sem bateria".
export const ETA_INV = 0.9;

export function consumoHora(h) {
  // perfil fixo: base 0,4 kWh, pico noturno 18-22h
  return 0.4 + (h >= 18 && h <= 22 ? 1.2 : 0) + (h >= 7 && h <= 9 ? 0.3 : 0);
}

export function solarHora(h, dia) {
  // meia senoide entre 6h e 18h; varia levemente por dia (determinístico)
  if (h < 6 || h >= 18) return 0;
  const k = 0.7 + 0.3 * ((dia * 7) % 10) / 10;
  return 3.2 * k * Math.sin(((h - 6 + 0.5) / 12) * Math.PI);
}

export function criarDados({ n = 60, comCusto = true } = {}) {
  const h = [];
  const fc = [];
  const util = [];
  const cost = [];
  for (let i = 0; i < n; i++) {
    let solDia = 0;
    for (let k = 0; k < 24; k++) {
      const s = solarHora(k, i);
      const L = consumoHora(k);
      const ac = ETA_INV * s;
      const g = Math.max(0, L - ac);
      const x = Math.max(0, ac - L);
      h.push([g, x, s, 0, 0, k >= 18 && k <= 22 ? 0.5 : 0.1]);
      solDia += s;
    }
    fc.push([0.8 * solDia, solDia, 'attrs']);
    util.push(i % 7 >= 5 ? 0 : 1);
    cost.push([0.9, 0.9, 0.8, 0.1, 0.05, 0.02]);
  }
  return {
    d0: '2026-03-01', n, h, fc, util,
    cost: comCusto ? cost : null,
    fixed: comCusto ? 30 : null,
    bills_used: 0, borrowed_days: 0, gaps: [], aviso_contas: null,
  };
}

export function regras(sobrescrever = {}) {
  return {
    cap: 10, socMax: 0.95, socMin: 0.05, dStart: 18, wP10: 0.75, folga: 1.2,
    wDay: 0.5, fDay: 1, corr: true, pmax: 5, etaBat: 0.957, etaInv: 0.9,
    tar: { fp: 0.83, int: 1.155, pt: 1.713, cred: 0.702 },
    ...sobrescrever,
  };
}
