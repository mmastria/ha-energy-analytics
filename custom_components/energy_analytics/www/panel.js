/* Energy Analytics — invólucro do painel (custom element `energy-analytics-panel`).
 *
 * É o elemento registrado na sidebar (const.PANEL_ELEMENT, module_url = este arquivo). Só desenha a
 * barra de abas e hospeda as duas telas:
 *   - Acompanhamento, Planner e Contas EDP -> planner.js (`energy-planner-view`); a 1ª é a padrão
 *   - Analytics -> analytics.js (`energy-analytics-view`), importado só na PRIMEIRA abertura da
 *                  aba (é ele que puxa o ECharts, ~1 MB)
 *
 * H1: `set hass` só GUARDA e repassa a referência às telas já montadas — nada de render nem de
 * callWS aqui. As telas ficam montadas e só são escondidas na troca de aba (desmontar descartaria o
 * gráfico e o estado de edição das regras).
 */
// Mesma query (?v=...) deste módulo vai nos irmãos, para o cache-busting do HA valer para todos.
const Q = new URL(import.meta.url).search;

const LS_TAB = 'energy_analytics.aba';
const TABS = [['acomp', 'Acompanhamento'], ['planner', 'Planner'], ['contas', 'Contas EDP'], ['analytics', 'Analytics']];
// Acompanhamento, Planner e Contas EDP são o mesmo elemento (planner.js), que troca de página por `page`.
const VIEW = id => (id === 'analytics' ? 'analytics' : 'planner');

const STYLE = `
  :host{
    --bg:#111; --card:#1c1c1c; --divider:#2a2a2a; --fg:#e1e1e1; --fg-dim:#9b9b9b; --accent:#03a9f4;
    display:flex; flex-direction:column; height:100vh; background:var(--bg); color:var(--fg);
    font-family:Roboto,-apple-system,"Segoe UI",sans-serif; font-size:14px;
  }
  *{box-sizing:border-box}
  .tabs{display:flex;align-items:flex-end;gap:4px;padding:0 16px;height:48px;flex:0 0 48px;
        background:var(--card);border-bottom:1px solid var(--divider)}
  #menu{display:none;font-size:20px;padding:12px 10px 9px}
  :host([narrow]) #menu{display:block}
  :host([narrow][data-tab=analytics]) #menu{display:none}  /* o Analytics tem o próprio ☰ */
  .tabs button{background:none;border:0;border-bottom:3px solid transparent;color:var(--fg-dim);
        font-family:inherit;font-size:15px;padding:12px 18px 9px;cursor:pointer}
  .tabs button:hover{color:var(--fg)}
  .tabs button[aria-selected=true]{color:#7fd4ff;border-bottom-color:var(--accent)}
  .tabs button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
  .body{flex:1;min-height:0;position:relative}
  .body > *{position:absolute;inset:0;height:100%}
  .body > [hidden]{display:none}
  .err{padding:24px;color:#ff8a80}
`;

class EnergyAnalyticsPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: 'open'});
    this._booted = false;
    this._tab = null;
    this._views = {};       // VIEW(aba) -> elemento já montado
    this._loading = {};     // import dinâmico em andamento (evita montar duas vezes)
  }

  // H1: só guarda e repassa. Repassar é atribuição de propriedade nas telas, que também só guardam.
  set hass(hass) {
    this._hass = hass;
    for (const v of Object.values(this._views)) v.hass = hass;
  }
  get hass() { return this._hass; }

  set narrow(v) {
    this._narrow = v;
    this.toggleAttribute('narrow', !!v);
    for (const el of Object.values(this._views)) el.narrow = v;
  }
  get narrow() { return this._narrow; }

  set route(v) { this._route = v; for (const el of Object.values(this._views)) el.route = v; }
  set panel(v) { this._panel = v; for (const el of Object.values(this._views)) el.panel = v; }

  connectedCallback() {
    if (this._booted) return;
    this._booted = true;
    const menu = '<button type="button" id="menu" title="menu" aria-label="menu">☰</button>';
    const tabs = menu + TABS.map(([id, label]) =>
      `<button type="button" role="tab" id="tab-${id}" data-tab="${id}" aria-selected="false">${label}</button>`).join('');
    this.shadowRoot.innerHTML =
      `<style>${STYLE}</style><div class="tabs" role="tablist">${tabs}</div><div class="body" id="body"></div>`;
    this.shadowRoot.querySelector('.tabs').addEventListener('click', e => {
      if (e.target.closest('#menu')) {
        this.dispatchEvent(new Event('hass-toggle-menu', {bubbles: true, composed: true}));
        return;
      }
      const b = e.target.closest('button[data-tab]');
      if (b) this.select(b.dataset.tab);
    });
    this.select(this._readTab());
  }

  _readTab() {
    try {
      const t = localStorage.getItem(LS_TAB);
      return TABS.some(([id]) => id === t) ? t : 'acomp';
    } catch (e) { return 'acomp'; }
  }

  _saveTab(t) {
    try { localStorage.setItem(LS_TAB, t); } catch (e) { /* sem persistência é aceitável */ }
  }

  select(id) {
    this._tab = id;
    this.dataset.tab = id;
    this._saveTab(id);
    for (const [t] of TABS) this.shadowRoot.getElementById('tab-' + t).setAttribute('aria-selected', String(t === id));
    const view = VIEW(id);
    for (const [k, v] of Object.entries(this._views)) v.hidden = k !== view;
    if (view === 'planner' && this._views.planner) this._views.planner.page = id;
    this._ensure(view);
  }

  // Monta a tela da aba na primeira vez; import dinâmico, então o Analytics (e o ECharts) só são
  // baixados se a aba for aberta.
  async _ensure(id) {
    if (this._views[id] || this._loading[id]) return;
    const mod = id === 'planner' ? 'planner.js' : 'analytics.js';   // id = VIEW(aba)
    const tag = id === 'planner' ? 'energy-planner-view' : 'energy-analytics-view';
    this._loading[id] = import(`./${mod}${Q}`);
    try {
      await this._loading[id];
    } catch (e) {
      const msg = document.createElement('div');
      msg.className = 'err';
      msg.textContent = `Não foi possível carregar a aba ${id}: ${e && e.message || e}`;
      msg.hidden = VIEW(this._tab) !== id;
      this.shadowRoot.getElementById('body').appendChild(msg);
      this._views[id] = msg;
      return;
    } finally {
      delete this._loading[id];
    }
    const el = document.createElement(tag);
    // hass/narrow ANTES de entrar no DOM: o connectedCallback das telas já precisa de `hass`.
    if (this._hass) el.hass = this._hass;
    if (this._narrow !== undefined) el.narrow = this._narrow;
    if (this._route !== undefined) el.route = this._route;
    if (this._panel !== undefined) el.panel = this._panel;
    el.hidden = VIEW(this._tab) !== id;
    if (id === 'planner') el.page = VIEW(this._tab) === id ? this._tab : 'acomp';
    this._views[id] = el;
    this.shadowRoot.getElementById('body').appendChild(el);
  }
}

if (!customElements.get('energy-analytics-panel')) customElements.define('energy-analytics-panel', EnergyAnalyticsPanel);
