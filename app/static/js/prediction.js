/*
 * Prediction page (Phase 2, weeks 4 and 5): model quality, one-variable-at-
 * a-time sensitivity and scenario comparison, each with a one-sentence answer.
 */
(function () {
  if (!window.Plotly || !window.VizKit || !window.MODEL) return;
  const M = window.MODEL, info = M.info;
  const { T, PALETTE, OTHER, esc, int, sig, words, withUnit, pct, merge, setCard, message, draw } = window.VizKit;
  const $ = (id) => document.getElementById(id);
  const UNIT = 'tons';
  const WARN_FILL = 'rgba(227,73,72,0.07)';

  async function getJSON(url, params) {
    const p = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => { if (v !== '' && v != null) p.set(k, v); });
    const res = await fetch(url + (p.toString() ? '?' + p : ''));
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || body.error || 'request failed (' + res.status + ')');
    return body;
  }

  // ---------- 1. How good is the model ----------
  function metricsInsight() {
    const best = info.metrics[info.best_model].test, base = info.metrics.baseline.test;
    const better = (1 - best.mae / base.mae) * 100;
    $('metrics-insight').innerHTML = 'On ' + info.split.test_year + ', a year it never saw, the <b>' + esc(info.best_label.split(' (')[0].toLowerCase()) +
      '</b> explains <b>' + Math.round(best.r2 * 100) + '%</b> of the differences between units. Its typical miss is ' + esc(withUnit(best.mae, UNIT)) +
      ' per unit, ' + Math.round(better) + '% smaller than guessing the average (' + esc(withUnit(base.mae, UNIT)) + ').';
  }

  async function renderFit() {
    message('chart-fit', 'Loading…');
    try {
      const d = await getJSON(M.predictions);
      const p = d.points;
      const pos = p.actual.map((a, i) => [a, p.predicted[i], p.name[i], p.fuel[i], p.unit_key[i]]).filter(([a, b]) => a > 0 && b > 0);
      const lo = Math.min(...pos.map((r) => Math.min(r[0], r[1]))), hi = Math.max(...pos.map((r) => Math.max(r[0], r[1])));
      draw('chart-fit', [
        { type: 'scattergl', mode: 'markers', x: pos.map((r) => r[0]), y: pos.map((r) => r[1]), text: pos.map((r) => r[2]),
          marker: { size: 6, color: PALETTE[0], opacity: 0.55, line: { width: 0.5, color: T.surface } },
          hovertemplate: '<b>%{text}</b><br>real %{x:,.0f} tons<br>predicted %{y:,.0f} tons<extra></extra>' },
        { type: 'scatter', mode: 'lines', x: [lo, hi], y: [lo, hi], line: { color: T.ink2, width: 1.5, dash: 'dot' }, hoverinfo: 'skip' },
      ], {
        xaxis: { title: { text: 'real CO₂ (tons, log scale)' }, type: 'log', tickformat: '~s' },
        yaxis: { title: { text: 'predicted CO₂ (tons, log scale)' }, type: 'log', tickformat: '~s' },
      }, 'predicted-vs-real-' + d.test_year, {
        header: ['unit', 'fuel', 'real CO2 (tons)', 'predicted CO2 (tons)', 'error (tons)'],
        rows: p.name.map((n, i) => [n, p.fuel[i], p.actual[i], p.predicted[i], p.predicted[i] - p.actual[i]]),
      });
      const within = p.actual.filter((a, i) => a >= 1000 && Math.abs(p.predicted[i] - a) / a <= 0.25).length;
      const big = p.actual.filter((a) => a >= 1000).length;
      $('chart-fit').on('plotly_click', (ev) => {
        const pt = ev.points && ev.points[0];
        if (pt && pt.curveNumber === 0) openUnit(pos[pt.pointIndex][4]);
      });
      setCard('chart-fit', {
        insight: '<b>' + pct((within / big) * 100) + '</b> of units emitting at least 1,000 tons are predicted within 25% of their real value.',
        foot: 'Click any dot to open that unit in “Try it” and see why it is close or off. Log scale: each step is 10× bigger. Units with zero CO₂ are not drawn (' +
          int.format(p.actual.length - pos.length) + ').',
      });
    } catch (e) { message('chart-fit', 'Could not load: ' + e.message); }
  }

  function renderImportance() {
    const rows = (info.features.importance || []).filter((r) => r.importance > 0);
    if (!rows.length) return message('chart-importance', 'Not available for this model.');
    const top = rows[0];
    draw('chart-importance', [{
      type: 'bar', orientation: 'h', x: rows.map((r) => r.importance).reverse(), y: rows.map((r) => r.label).reverse(),
      marker: { color: PALETTE[0] }, text: rows.map((r) => words(r.importance)).reverse(), textposition: 'outside', cliponaxis: false,
      textfont: { color: T.ink2, size: 12 },
      hovertemplate: '<b>%{y}</b><br>shuffling it adds %{x:,.0f} tons to the typical error<extra></extra>',
    }], {
      bargap: 0.4, margin: { l: 10, r: 70 },
      xaxis: { title: { text: 'extra error when shuffled (tons)' }, tickformat: '~s' },
      yaxis: { showgrid: false, tickfont: { color: T.ink, size: 12 } },
    }, 'what-the-model-relies-on', { header: ['input', 'extra error when shuffled (tons)'], rows: rows.map((r) => [r.label, r.importance]) });
    setCard('chart-importance', {
      insight: 'The model leans most on <b>' + esc(top.label.toLowerCase()) + '</b>: scrambling it adds about ' + esc(withUnit(top.importance, UNIT)) +
        ' to the typical error. Inputs not shown barely matter.',
      foot: 'Permutation importance on the validation year (' + info.split.validation_year + ').',
    });
  }

  // ---------- 2. Sensitivity: one variable at a time ----------
  async function renderSens() {
    message('chart-sens', 'Loading…');
    try {
      const d = await getJSON(M.sensitivity, { variable: $('s-var').value, unit: $('s-unit').value, steps: 30 });
      const r = d.training_range, b = d.baseline;
      const yMax = Math.max(...d.y, b.prediction) * 1.08;
      const shapes = [];
      if (d.x[0] < r.min) shapes.push({ type: 'rect', xref: 'x', yref: 'paper', x0: d.x[0], x1: r.min, y0: 0, y1: 1, fillcolor: WARN_FILL, line: { width: 0 }, layer: 'below' });
      if (d.x[d.x.length - 1] > r.max) shapes.push({ type: 'rect', xref: 'x', yref: 'paper', x0: r.max, x1: d.x[d.x.length - 1], y0: 0, y1: 1, fillcolor: WARN_FILL, line: { width: 0 }, layer: 'below' });
      draw('chart-sens', [
        { type: 'scatter', mode: 'lines', name: 'Prediction', x: d.x, y: d.y, line: { width: 2, color: PALETTE[0] },
          customdata: d.in_range.map((ok) => (ok ? 'inside the training range' : 'OUTSIDE the training range: the model is guessing')),
          hovertemplate: esc(d.label) + ' %{x:,.0f} ' + esc(d.unit) + '<br>predicted %{y:,.0f} tons<br><span style="color:' + T.muted + '">%{customdata}</span><extra></extra>' },
        { type: 'scatter', mode: 'markers', name: 'This unit now', x: [b.x], y: [b.prediction],
          marker: { size: 12, color: PALETTE[1], line: { width: 2, color: T.surface } },
          hovertemplate: '<b>Baseline</b><br>' + esc(d.label) + ' %{x:,.0f} ' + esc(d.unit) + '<br>predicted %{y:,.0f} tons<extra></extra>' },
      ], {
        shapes, showlegend: true,
        annotations: shapes.length ? [{ xref: 'x', yref: 'paper', x: shapes[shapes.length - 1].x0, y: 1, xanchor: 'left', yanchor: 'top',
          text: ' outside training data', showarrow: false, font: { size: 11, color: '#b8302f' } }] : [],
        xaxis: { title: { text: d.label + ' (' + d.unit + ')' }, tickformat: '~s', showgrid: false },
        yaxis: { title: { text: 'predicted CO₂ (tons)' }, tickformat: '~s', rangemode: 'tozero', range: [0, yMax] },
      }, 'sensitivity-' + d.variable, {
        header: [d.label + ' (' + d.unit + ')', 'predicted CO2 (tons)', 'inside training range'],
        rows: d.x.map((x, i) => [x, d.y[i], d.in_range[i] ? 'yes' : 'no']),
      });
      const inside = d.x.map((x, i) => [x, d.y[i]]).filter((_, i) => d.in_range[i]);
      const [x0, y0] = inside[0], [x1, y1] = inside[inside.length - 1];
      const flatAfter = d.y.slice(-4).every((v) => Math.abs(v - d.y[d.y.length - 1]) < 1e-6);
      let insight = 'For <b>' + esc(b.name) + '</b>, raising ' + esc(d.label.toLowerCase()) + ' from ' + esc(words(x0)) + ' to ' + esc(words(x1)) + ' ' + esc(d.unit) +
        ' moves predicted CO₂ from ' + esc(withUnit(y0, UNIT)) + ' to ' + esc(withUnit(y1, UNIT)) + '. Its baseline (orange dot): ' + esc(withUnit(b.prediction, UNIT)) +
        (b.actual != null ? ', against a real ' + esc(withUnit(b.actual, UNIT)) : '') + '.';
      if (flatAfter && shapes.length) insight += ' Past the training data the line goes flat: tree models cannot extrapolate, which is why that zone is shaded.';
      const held = Object.entries(d.held_constant).map(([k, v]) => (info.feature_info[k] ? info.feature_info[k].label : k) + ' = ' + (typeof v === 'number' ? words(v) : v)).join('; ');
      setCard('chart-sens', {
        title: 'What if only ' + d.label.toLowerCase() + ' changes?',
        sub: 'One variable at a time. Held constant: ' + held + '.',
        insight,
        foot: 'Training range: ' + words(r.min) + ' to ' + words(r.max) + ' ' + d.unit + '. Shaded: outside it, where predictions are not reliable.' +
          (d.warnings.length ? ' ' + d.warnings.join(' ') : ''),
        warn: d.warnings.length > 0,
      });
    } catch (e) { message('chart-sens', 'Could not load: ' + e.message); }
  }

  // ---------- 3. Scenarios ----------
  function scenarioParams() {
    return { unit: $('c-unit').value, gross_load: $('c-load').value, operating_time: $('c-hours').value };
  }
  function downloadLinks() {
    const p = new URLSearchParams(Object.entries(scenarioParams()).filter(([, v]) => v !== ''));
    $('scen-xlsx').href = M.scenariosDownload + '?' + p + '&format=xlsx';
    $('scen-csv').href = M.scenariosDownload + '?' + p + '&format=csv';
  }
  async function renderScen() {
    message('chart-scen', 'Loading…');
    downloadLinks();
    const box = $('scen-warnings');
    box.hidden = true;
    try {
      const d = await getJSON(M.scenarios, scenarioParams());
      const labels = ['Baseline (no change)', ...d.scenarios.map((s) => s.label)];
      const values = [d.baseline, ...d.scenarios.map((s) => s.prediction)];
      const changes = [null, ...d.scenarios.map((s) => s.pct_change)];
      const div = Math.max(...values) >= 1e9 ? 1e9 : Math.max(...values) >= 1e6 ? 1e6 : 1;
      const word = div === 1e9 ? 'billion ' : div === 1e6 ? 'million ' : '';
      draw('chart-scen', [{
        type: 'bar', orientation: 'h', y: labels.slice().reverse(), x: values.map((v) => v / div).reverse(),
        marker: { color: labels.map((l, i) => (i === 0 ? OTHER : d.scenarios[i - 1].warnings.length ? '#e34948' : PALETTE[0])).reverse() },
        text: values.map((v, i) => words(v) + (changes[i] == null ? '' : '  (' + (changes[i] > 0 ? '+' : '') + sig(changes[i], 3) + '%)')).reverse(),
        textposition: 'outside', cliponaxis: false, textfont: { color: T.ink2, size: 12 },
        hovertemplate: '<b>%{y}</b><br>%{text} tons<extra></extra>',
      }], {
        bargap: 0.45, margin: { l: 10, r: 150 },
        xaxis: { title: { text: word + 'tons of CO₂ (predicted)' }, rangemode: 'tozero', tickformat: ',~r' },
        yaxis: { showgrid: false, tickfont: { color: T.ink, size: 12 }, automargin: true },
      }, 'scenarios', {
        header: ['scenario', 'predicted CO2 (tons)', 'change (tons)', 'change (%)', 'warnings'],
        rows: [['Baseline (no change)', d.baseline, 0, 0, ''], ...d.scenarios.map((s) => [s.label, s.prediction, s.change, s.pct_change, s.warnings.join(' ')])],
      });
      const biggest = d.scenarios.slice().sort((a, b) => Math.abs(b.pct_change) - Math.abs(a.pct_change))[0];
      setCard('chart-scen', {
        title: 'What if we change the plan? ' + (d.unit_key ? '' : '(all ' + info.split.test_year + ' units)'),
        sub: d.scope + '. Grey bar: the baseline prediction; red bars: scenarios with values outside the training data.',
        insight: 'Baseline: <b>' + esc(withUnit(d.baseline, UNIT)) + '</b> of CO₂' + (d.actual != null ? ' (real: ' + esc(withUnit(d.actual, UNIT)) + ')' : '') +
          '. The biggest effect: <b>' + esc(biggest.label.toLowerCase()) + '</b>, ' + (biggest.pct_change > 0 ? '+' : '') + sig(biggest.pct_change, 3) + '% (' +
          (biggest.change > 0 ? '+' : '−') + esc(withUnit(Math.abs(biggest.change), UNIT)) + ').',
        foot: d.formula + '.',
      });
      const warnings = d.scenarios.flatMap((s) => s.warnings.map((w) => s.label + ': ' + w));
      if (warnings.length) {
        box.innerHTML = '<b>Outside the training data.</b> ' + warnings.map(esc).join('<br>');
        box.hidden = false;
      }
    } catch (e) { message('chart-scen', 'Could not load: ' + e.message); }
  }

  // ---------- 4. Try it: predict one unit, and why it is close or off ----------
  const NUM = ['gross_load', 'operating_time'];
  const CAT = ['primary_fuel', 'unit_type', 'has_so2_control', 'has_nox_control', 'has_pm_control'];
  const VERDICT = { 'very close': 'v-good', close: 'v-ok', off: 'v-off', 'way off': 'v-bad' };
  let current = { unit: '', real: null };
  // Signed % error: small misses keep two decimals so "0%" never hides a real miss.
  const signed = (v) => (v > 0 ? '+' : v < 0 ? '−' : '') + (Math.abs(v) < 1 ? Math.abs(v).toFixed(2) + '%' : pct(Math.abs(v)));
  const firstSentence = (t) => t.split(/(?<=\.)\s+(?=[A-Z])/)[0];

  function fillChoices() {
    CAT.forEach((f) => {
      const sel = $('t-' + f);
      const opts = f.startsWith('has_') ? ['yes', 'no'] : (info.ranges[f] || []);
      sel.innerHTML = opts.map((o) => '<option value="' + esc(o) + '">' + esc(o) + '</option>').join('');
    });
  }
  function setInputs(inputs) {
    NUM.forEach((f) => { $('t-' + f).value = inputs[f] == null ? '' : Math.round(inputs[f] * 100) / 100; });
    CAT.forEach((f) => {
      const sel = $('t-' + f);
      if (![...sel.options].some((o) => o.value === inputs[f])) sel.insertAdjacentHTML('beforeend', '<option>' + esc(inputs[f]) + '</option>');
      sel.value = inputs[f];
    });
    markEdited();
  }
  function markEdited() {
    if (!current.real) return;
    NUM.forEach((f) => {
      const v = $('t-' + f).value, r = current.real[f];
      const same = (v === '' && r == null) || (v !== '' && r != null && Math.abs(Number(v) - r) < 0.01);
      $('t-' + f).classList.toggle('edited', !same);
    });
    CAT.forEach((f) => $('t-' + f).classList.toggle('edited', $('t-' + f).value !== current.real[f]));
  }
  function formParams() {
    const p = { unit: current.unit };
    NUM.forEach((f) => { p[f] = $('t-' + f).value; });
    CAT.forEach((f) => { p[f] = $('t-' + f).value; });
    return p;
  }
  async function predict(params, loadInputs) {
    $('t-reasons').innerHTML = '<li class="info">Predicting…</li>';
    try {
      const q = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => { if (v != null) q.set(k, v); });
      if (!params.unit) q.delete('unit');
      const res = await fetch(M.predict + '?' + q);
      const d = await res.json();
      if (!res.ok) throw new Error(d.detail || d.error);
      if (loadInputs) { current = { unit: d.unit_key || '', real: d.real_inputs }; setInputs(d.inputs); }
      showResult(d);
    } catch (e) { $('t-reasons').innerHTML = '<li class="bad">' + esc(e.message) + '</li>'; }
  }
  function showResult(d) {
    const edited = d.edited.length > 0;
    $('t-name').textContent = d.name;
    $('t-sub').textContent = edited
      ? 'What if: you changed ' + d.edited.map((f) => info.feature_info[f].label.toLowerCase()).join(', ') + '. There is no real value for these inputs.'
      : d.unit_key ? 'Its real record for ' + d.year + ', the test year the model never saw.' : 'A made-up typical unit, so there is no real value to compare.';
    $('t-pred').textContent = withUnit(d.prediction, UNIT);
    $('t-real').textContent = d.actual != null ? withUnit(d.actual, UNIT) : (edited && d.real_value != null ? 'was ' + words(d.real_value) : '–');
    $('t-err').textContent = d.pct_error != null ? signed(d.pct_error) : '–';
    const v = $('t-verdict');
    v.className = 'verdict ' + (d.verdict ? VERDICT[d.verdict] : 'v-what');
    v.textContent = d.verdict
      ? 'Prediction is ' + d.verdict + ': ' + (d.pct_error > 0 ? 'too high by ' : 'too low by ') + withUnit(Math.abs(d.error), UNIT)
      : 'What-if prediction';
    $('t-why-title').textContent = d.verdict ? (d.verdict.includes('close') ? 'Why is it close?' : 'Why is it off?') : 'What the model notices';
    $('t-reasons').innerHTML = d.reasons.map((r) => '<li class="' + r.kind + '">' + esc(r.text) + '</li>').join('');
    drawRange(d);
  }
  function drawRange(d) {
    const pts = [d.prediction, d.actual, d.range && d.range.low, d.range && d.range.high].filter((x) => x != null);
    const hi = Math.max(...pts) * 1.1 || 1;
    const traces = [];
    if (d.range) traces.push({ type: 'scatter', mode: 'lines', x: [d.range.low, d.range.high], y: [0, 0], line: { width: 10, color: '#cde2fb' },
      hovertemplate: 'Most of the model\'s ' + d.range.trees + ' trees answer<br>between ' + words(d.range.low) + ' and ' + words(d.range.high) + ' tons<extra></extra>', name: 'trees' });
    traces.push({ type: 'scatter', mode: 'markers+text', x: [d.prediction], y: [0], marker: { size: 16, color: PALETTE[0], line: { width: 2, color: T.surface } },
      text: ['predicted'], textposition: 'top center', textfont: { color: PALETTE[0], size: 12 }, hovertemplate: 'predicted %{x:,.0f} tons<extra></extra>' });
    if (d.actual != null) traces.push({ type: 'scatter', mode: 'markers+text', x: [d.actual], y: [0], marker: { size: 16, color: PALETTE[1], symbol: 'diamond', line: { width: 2, color: T.surface } },
      text: ['real'], textposition: 'bottom center', textfont: { color: PALETTE[1], size: 12 }, hovertemplate: 'real %{x:,.0f} tons<extra></extra>' });
    Plotly.react('chart-try', traces, VizKit.layout({
      margin: { t: 22, r: 16, b: 34, l: 16 }, height: 120,
      xaxis: { range: [0, hi], tickformat: '~s', title: { text: 'tons of CO₂' } },
      yaxis: { visible: false, range: [-1, 1] },
    }), { responsive: true, displayModeBar: false });
  }

  // Search box
  let timer = null;
  $('t-q').addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const q = $('t-q').value.trim(), box = $('t-results');
      if (q.length < 2) { box.hidden = true; return; }
      const d = await getJSON(M.units, { q, limit: 12 }).catch(() => ({ units: [] }));
      box.innerHTML = d.units.length ? d.units.map((u) => '<button type="button" data-unit="' + u.unit_key + '"><span>' + esc(u.name) + '</span><small>' +
        esc(u.fuel) + ' · ' + (u.verdict || '') + '</small></button>').join('') : '<div class="p-2 small text-body-secondary">No ' + info.split.test_year + ' unit matches.</div>';
      box.hidden = false;
    }, 200);
  });
  $('t-results').addEventListener('click', (e) => {
    const b = e.target.closest('[data-unit]');
    if (!b) return;
    $('t-results').hidden = true;
    $('t-q').value = b.querySelector('span').textContent;
    predict({ unit: b.dataset.unit }, true);
  });
  document.addEventListener('click', (e) => { if (!e.target.closest('.try-search')) $('t-results').hidden = true; });
  $('t-unit').addEventListener('change', () => predict({ unit: $('t-unit').value }, true));
  $('try-form').addEventListener('submit', (e) => { e.preventDefault(); predict(formParams(), false); });
  $('try-form').addEventListener('input', markEdited);
  $('t-reset').addEventListener('click', () => predict({ unit: current.unit }, true));

  async function renderHighlights() {
    try {
      const d = await getJSON(M.highlights, { n: 8 });
      const row = (u) => '<tr data-unit="' + u.unit_key + '"><td><b>' + esc(u.name) + '</b><div class="why">' + esc(firstSentence(u.reason)) + '</div></td>' +
        '<td class="text-end text-nowrap">' + esc(words(u.predicted)) + '<div class="why">real ' + esc(words(u.actual)) + '</div></td>' +
        '<td class="text-end text-nowrap"><span class="verdict ' + VERDICT[u.verdict] + '">' + signed(u.pct_error) + '</span></td></tr>';
      const head = '<thead><tr><th>Unit and main reason</th><th class="text-end">Predicted</th><th class="text-end">Miss</th></tr></thead>';
      $('hl-closest').innerHTML = head + '<tbody>' + d.closest.map(row).join('') + '</tbody>';
      $('hl-misses').innerHTML = head + '<tbody>' + d.misses.map(row).join('') + '</tbody>';
      const s = d.summary;
      $('hl-summary').innerHTML = 'Of the ' + int.format(s.units) + ' units emitting at least 10,000 tons in ' + info.split.test_year + ', <b>' + pct(s.within_10 * 100) +
        '</b> are predicted within 10% and <b>' + pct(s.within_25 * 100) + '</b> within 25%.' +
        (s.share_of_big_misses_without_electricity != null ? ' Among those missed by more than half, <b>' + pct(s.share_of_big_misses_without_electricity * 100) +
          '</b> reported no electricity at all, so the model had to guess their size.' : '');
    } catch (e) { $('hl-summary').textContent = 'Could not load the examples: ' + e.message; }
  }
  document.querySelectorAll('.hl-table').forEach((t) => t.addEventListener('click', (e) => {
    const r = e.target.closest('[data-unit]');
    if (!r) return;
    predict({ unit: r.dataset.unit }, true);
    $('pane-try').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }));
  function renderTry() { fillChoices(); predict({ unit: '' }, true); renderHighlights(); }

  // Clicking a dot on the predicted-vs-real chart opens that unit in "Try it".
  function openUnit(key) {
    const btn = document.querySelector('[data-pane="try"]');
    window.bootstrap ? bootstrap.Tab.getOrCreateInstance(btn).show() : btn.click();
    setTimeout(() => predict({ unit: key }, true), rendered.has('try') ? 0 : 400);
  }

  // ---------- year chooser ----------
  function checkYears() {
    const form = $('years-form'), out = $('years-check');
    if (!form) return;
    const train = [...form.querySelectorAll('[name=train_years]:checked')].map((x) => +x.value);
    const val = +((form.querySelector('[name=validation_year]:checked') || {}).value || 0);
    const test = +((form.querySelector('[name=test_year]:checked') || {}).value || 0);
    let msg = '', warn = false;
    if (!train.length || !val || !test) { msg = 'Pick at least one year to learn from, one to choose the model and one to test.'; warn = true; }
    else if (train.includes(val) || train.includes(test) || val === test) { msg = 'Each year can only have one job.'; warn = true; }
    else if (Math.max(...train) >= val || val >= test) { msg = 'Not in time order: the app will refuse, because the model would learn from the future it is tested on.'; warn = true; }
    else msg = 'Learn from ' + train.join(', ') + ' → choose the model on ' + val + ' → final test on ' + test + '.';
    out.textContent = msg;
    out.classList.toggle('warn', warn);
  }
  if ($('years-form')) {
    $('years-form').addEventListener('change', (e) => {
      // A year picked for validation or test stops being a training year.
      if (e.target.type === 'radio') {
        const box = $('years-form').querySelector('[name=train_years][value="' + e.target.value + '"]');
        if (box) box.checked = false;
      }
      checkYears();
    });
    $('years-form').addEventListener('submit', (e) => {
      const b = e.submitter;
      if (b) setTimeout(() => { b.disabled = true; b.textContent = 'Training… about 10 seconds'; }, 0);
    });
    checkYears();
  }

  // ---------- wiring ----------
  const rendered = new Set();
  const panes = { model: () => { metricsInsight(); renderFit(); renderImportance(); }, try: renderTry, sens: renderSens, scen: renderScen, how: () => {} };
  function ensure(key) {
    if (!rendered.has(key)) { rendered.add(key); panes[key](); return; }
    document.querySelectorAll('#pane-' + key + ' .js-plotly-plot').forEach((el) => Plotly.Plots.resize(el));
  }
  document.querySelectorAll('[data-pane]').forEach((btn) => btn.addEventListener('shown.bs.tab', () => ensure(btn.dataset.pane)));
  ['s-var', 's-unit'].forEach((id) => $(id).addEventListener('change', renderSens));
  $('c-unit').addEventListener('change', renderScen);
  $('c-run').addEventListener('click', renderScen);
  ensure('model');
})();
