/*
 * Shared chart kit for the Phase 2 chart pages (visualization dashboard,
 * prediction): design tokens, numbers in words, Plotly layout, and chart
 * cards with Image / Data / Table buttons. Data downloads start with "#"
 * lines saying what the chart is, when it was made and from which page,
 * so an exported file can be traced back and reproduced.
 */
(function () {
  if (!window.Plotly) return;
  const $ = (id) => document.getElementById(id);
  // ---------- design tokens ----------
  const T = { ink: '#0f172a', ink2: '#475569', muted: '#7c8696', grid: '#eceff3', axis: '#cfd6de', surface: '#ffffff' };
  // Validated categorical palette, assigned in fixed order (never cycled).
  const PALETTE = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'];
  const OTHER = '#a3acb8';
  const THIN = '#b7d3f6'; // years with little data loaded
  const SEQUENTIAL = [[0, '#cde2fb'], [0.25, '#86b6ef'], [0.5, '#3987e5'], [0.75, '#1c5cab'], [1, '#0d366b']];
  const DIVERGING = [[0, '#184f95'], [0.25, '#86b6ef'], [0.5, '#f0efec'], [0.75, '#ef9a99'], [1, '#b8302f']];
  const FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
  const FILTERS = [['state', 'f-state'], ['fuel', 'f-fuel'], ['year_min', 'f-ymin'], ['year_max', 'f-ymax']];

  // ---------- numbers in words ----------
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const int = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
  function sig(v, digits = 3) {
    if (v === null || v === undefined || !isFinite(v)) return '–';
    if (v === 0) return '0';
    const n = Number(Number(v).toPrecision(digits));
    return Math.abs(n) >= 1000 ? int.format(n) : n.toLocaleString('en-US', { maximumFractionDigits: 6 });
  }
  function scaleFor(maxAbs) {
    if (maxAbs >= 1e12) return { div: 1e12, word: 'trillion' };
    if (maxAbs >= 1e9) return { div: 1e9, word: 'billion' };
    if (maxAbs >= 1e6) return { div: 1e6, word: 'million' };
    return { div: 1, word: '' };
  }
  function words(v) {
    if (v === null || v === undefined || !isFinite(v)) return 'not reported';
    const a = Math.abs(v);
    if (a >= 1e12) return sig(v / 1e12) + ' trillion';
    if (a >= 1e9) return sig(v / 1e9) + ' billion';
    if (a >= 1e6) return sig(v / 1e6) + ' million';
    return sig(v);
  }
  const withUnit = (v, unit) => words(v) + ' ' + unit;
  const pct = (v) => (v >= 10 || v <= -10 ? Math.round(v) : Math.round(v * 10) / 10) + '%';
  // Lower-case a leading word for mid-sentence use, but never an acronym (CO₂, NOx, SO₂).
  const lc = (s) => (/^[A-Z][a-z]/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s);
  // Chemical formulas with real subscripts: "kg SO2 eq" -> "kg SO₂ eq".
  const chem = (s) => String(s).replace(/CO2/g, 'CO₂').replace(/SO2/g, 'SO₂').replace(/\bO3\b/g, 'O₃');
  function quantile(sorted, q) {
    if (!sorted.length) return null;
    const pos = (sorted.length - 1) * q, lo = Math.floor(pos), hi = Math.ceil(pos);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
  }

  // ---------- layout ----------
  function merge(base, extra) {
    const out = Object.assign({}, base);
    Object.entries(extra || {}).forEach(([k, v]) => {
      out[k] = v && typeof v === 'object' && !Array.isArray(v) && base[k] && typeof base[k] === 'object' ? merge(base[k], v) : v;
    });
    return out;
  }
  const axis = {
    gridcolor: T.grid, linecolor: T.axis, zeroline: false, automargin: true, ticks: '',
    tickfont: { color: T.muted, size: 12 }, title: { font: { color: T.ink2, size: 12 }, standoff: 10 },
  };
  function layout(extra) {
    return merge({
      font: { family: FONT, size: 13, color: T.ink2 },
      paper_bgcolor: T.surface, plot_bgcolor: T.surface, colorway: PALETTE,
      margin: { t: 12, r: 24, b: 44, l: 56 },
      hoverlabel: { bgcolor: '#ffffff', bordercolor: T.axis, font: { family: FONT, color: T.ink, size: 13 }, align: 'left' },
      xaxis: axis, yaxis: axis, showlegend: false,
      legend: { orientation: 'h', x: 0, y: 1.12, font: { color: T.ink2, size: 12 } },
      barcornerradius: 4,
    }, extra);
  }
  const config = { responsive: true, displayModeBar: false };

  // ---------- cards ----------
  const card = (id) => $('card-' + id);
  function setCard(id, parts) {
    const c = card(id);
    if (!c) return;
    if (parts.title !== undefined) c.querySelector('[data-title]').textContent = parts.title;
    if (parts.sub !== undefined) c.querySelector('[data-sub]').textContent = parts.sub;
    if (parts.insight !== undefined) c.querySelector('[data-insight]').innerHTML = parts.insight;
    if (parts.foot !== undefined) {
      const f = c.querySelector('[data-foot]');
      f.innerHTML = parts.foot || '';
      f.classList.toggle('warn', Boolean(parts.warn));
    }
  }
  function message(id, text) {
    const el = $(id);
    Plotly.purge(el);
    el.innerHTML = '<div class="viz-empty">' + esc(text) + '</div>';
    el._vizTable = null;
    setCard(id, { insight: '' });
    const t = card(id) && card(id).querySelector('[data-table]');
    if (t) t.hidden = true;
  }
  function draw(id, traces, lay, name, table) {
    const el = $(id);
    Plotly.purge(el);
    el.innerHTML = '';
    Plotly.newPlot(el, traces, layout(lay), config);
    el._vizTable = table;
    el._vizName = name;
    const c = card(id);
    if (c && c.querySelector('[data-action="table"]').getAttribute('aria-pressed') === 'true') showTable(id);
  }

  // Image: the chart with its question as a title, at a presentation size.
  function downloadImage(id) {
    const el = $(id);
    if (!el || !el.data) return;
    const title = card(id).querySelector('[data-title]').textContent;
    const fig = {
      data: el.data,
      layout: merge(el.layout, { title: { text: title, x: 0.02, xanchor: 'left', font: { size: 18, color: T.ink } }, margin: { t: 70 } }),
    };
    Plotly.toImage(fig, { format: 'png', width: 1400, height: el.classList.contains('tall') ? 900 : 700, scale: 2 }).then((url) => {
      const a = document.createElement('a');
      a.href = url; a.download = (el._vizName || 'chart') + '.png';
      document.body.appendChild(a); a.click(); a.remove();
    });
  }
  function downloadCSV(id) {
    const el = $(id);
    const table = el && el._vizTable;
    if (!table) return;
    const cell = (v) => { const s = v === null || v === undefined ? '' : String(v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    // Metadata first, as "#" lines: what the chart is, when, and from which page and filters.
    const c = card(id);
    const foot = c ? c.querySelector('[data-foot]').textContent.trim().replace(/\s+/g, ' ') : '';
    const meta = [
      '# epaData chart data',
      '# chart: ' + (c ? c.querySelector('[data-title]').textContent : id),
      '# generated: ' + new Date().toISOString(),
      '# page (filters and settings): ' + window.location.href,
      ...(foot ? ['# note: ' + foot] : []),
      ...(window.VIZ_META ? window.VIZ_META().map((line) => '# ' + line) : []),
    ];
    const text = '﻿' + [...meta.map((m) => [m]), table.header, ...table.rows].map((r) => r.map(cell).join(',')).join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
    a.download = (el._vizName || 'chart') + '.csv';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  const MAX_TABLE_ROWS = 200;
  function showTable(id) {
    const el = $(id), box = card(id).querySelector('[data-table]');
    const table = el._vizTable;
    if (!table) { box.hidden = true; return; }
    const show = (v) => (typeof v === 'number' ? sig(v, 4) : esc(v ?? ''));
    const rows = table.rows.slice(0, MAX_TABLE_ROWS);
    box.innerHTML = '<table class="table table-sm table-striped"><thead><tr>' +
      table.header.map((h) => '<th scope="col">' + esc(h) + '</th>').join('') + '</tr></thead><tbody>' +
      rows.map((r) => '<tr>' + r.map((v) => '<td>' + show(v) + '</td>').join('') + '</tr>').join('') +
      '</tbody></table>' + (table.rows.length > MAX_TABLE_ROWS
        ? '<div class="c-foot px-2 pb-2">First ' + MAX_TABLE_ROWS + ' of ' + int.format(table.rows.length) + ' rows. Use Data for all of them.</div>' : '');
    box.hidden = false;
  }
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-action]');
    if (!btn) return;
    const id = btn.dataset.chart;
    if (btn.dataset.action === 'png') downloadImage(id);
    if (btn.dataset.action === 'csv') downloadCSV(id);
    if (btn.dataset.action === 'table') {
      const on = btn.getAttribute('aria-pressed') !== 'true';
      btn.setAttribute('aria-pressed', String(on));
      if (on) showTable(id); else card(id).querySelector('[data-table]').hidden = true;
    }
  });


  window.VizKit = { T, PALETTE, OTHER, THIN, SEQUENTIAL, DIVERGING, FONT, esc, int, sig, scaleFor, words, withUnit, pct, lc, chem, quantile, merge, layout, card, setCard, message, draw };
})();
