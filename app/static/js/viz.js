/*
 * Visualization dashboard (Phase 2, week 3), written for readers who are not
 * data specialists:
 *   - every chart sits in a card whose title asks a plain question and whose
 *     first line answers it in one sentence, calculated from the data;
 *   - big numbers are written in words ("1.4 billion tons");
 *   - quiet chrome (hairline grid, thin marks), colour-blind-safe colours;
 *   - Image / Data / Table buttons on every card.
 * Chart data comes from /api/viz/..., the same analysis engine as the
 * statistics, comparison and TRACI pages. Filters live in the page address.
 */
(function () {
  if (!window.Plotly || !document.getElementById('chart-ts')) return;
  const U = window.VIZ;
  const $ = (id) => document.getElementById(id);

  const { T, PALETTE, OTHER, THIN, SEQUENTIAL, DIVERGING, FONT, esc, int, sig, scaleFor, words, withUnit, pct, lc, chem, quantile, merge, layout, card, setCard, message, draw } = window.VizKit;

  // ---------- filters, kept in the address ----------
  const FILTERS = [['state', 'f-state'], ['fuel', 'f-fuel'], ['year_min', 'f-ymin'], ['year_max', 'f-ymax']];
  function filterParams() {
    const p = new URLSearchParams();
    FILTERS.forEach(([key, id]) => { const v = $(id).value; if (v) p.set(key, v); });
    return p;
  }
  function filtersFromAddress() {
    const p = new URLSearchParams(window.location.search);
    FILTERS.forEach(([key, id]) => {
      const v = p.get(key);
      if (v && [...$(id).options].some((o) => o.value === v)) $(id).value = v;
    });
  }
  function saveFiltersInAddress() {
    const q = filterParams().toString();
    history.replaceState(null, '', window.location.pathname + (q ? '?' + q : ''));
  }
  // A chart's own year menu stays inside the From/To years.
  function yearInRange(id) {
    const sel = $(id);
    const lo = Number($('f-ymin').value) || -Infinity, hi = Number($('f-ymax').value) || Infinity;
    if (sel.value === '' || (Number(sel.value) >= lo && Number(sel.value) <= hi)) return sel.value;
    const options = [...sel.options].map((o) => o.value);
    if (options.includes('')) { sel.value = ''; return ''; }
    const inside = options.map(Number).filter((y) => y >= lo && y <= hi);
    if (inside.length) sel.value = String(Math.max(...inside));
    return sel.value;
  }
  const yearText = (id) => ($(id).value ? $(id).value : 'All selected years');

  async function getJSON(url, extra) {
    const p = filterParams();
    Object.entries(extra || {}).forEach(([k, v]) => { if (v !== '' && v != null) p.set(k, v); });
    const res = await fetch(url + '?' + p.toString());
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || body.error || 'request failed (' + res.status + ')');
    return body;
  }

  // Years with far fewer records than usual: their totals drop because data is missing.
  function thinYears(byYear) {
    const counts = Object.values(byYear);
    if (counts.length < 2) return new Set();
    const median = counts.slice().sort((a, b) => a - b)[Math.floor(counts.length / 2)];
    return new Set(Object.entries(byYear).filter(([, n]) => n < median / 2).map(([y]) => Number(y)));
  }
  function thinNote(thin, byYear) {
    if (!thin.size) return '';
    return 'Hollow or pale marks: ' + [...thin].map((y) => y + ' (only ' + int.format(byYear[y]) + ' records loaded)').join(', ') +
      '. Their totals look low because data is missing, not because emissions fell.';
  }

  // ---------- headline numbers ----------
  async function renderKpis() {
    const set = (key, value, sub) => {
      const k = document.querySelector('[data-kpi="' + key + '"]');
      k.querySelector('.k-value').textContent = value;
      k.querySelector('.k-sub').textContent = sub;
    };
    try {
      const d = await getJSON(U.summary, {});
      set('co2', words(d.co2_mass), 'tons of CO₂');
      set('load', words(d.gross_load), 'MWh (megawatt-hours)');
      set('rate', sig(d.co2_intensity, 2), 'tons of CO₂ per MWh · lower is cleaner');
      set('plants', int.format(d.facilities), int.format(d.units) + ' units in ' + d.states + ' state' + (d.states === 1 ? '' : 's'));
      const ys = d.years;
      set('years', ys.length ? (ys.length > 1 ? ys[0] + '–' + ys[ys.length - 1] : String(ys[0])) : '–',
        ys.length + ' year' + (ys.length === 1 ? '' : 's') + ' · ' + int.format(d.records) + ' records');
    } catch (e) { set('co2', '–', 'Could not load: ' + e.message); }
  }

  // ---------- 1. Over time ----------
  async function renderTrends() {
    message('chart-ts', 'Loading…');
    try {
      const d = await getJSON(U.timeseries, { metric: $('ts-metric').value, group: $('ts-group').value });
      if (!d.series.length) return message('chart-ts', 'No data for these filters.');
      const thin = thinYears(d.records_by_year);
      const all = d.series.flatMap((s) => s.y).filter((v) => v !== null);
      const sc = scaleFor(Math.max(...all.map(Math.abs)));
      const single = d.series.length === 1;
      // Every year from first to last: a year with no data, or very little, breaks the line
      // instead of being joined to its neighbours as if it were a real drop.
      const xsAll = d.series.flatMap((s) => s.x);
      const span = [];
      for (let y = Math.min(...xsAll); y <= Math.max(...xsAll); y++) span.push(y);
      const missingYears = span.filter((y) => !(String(y) in d.records_by_year));
      const traces = [];
      d.series.forEach((s, i) => {
        const color = single ? PALETTE[0] : PALETTE[i];
        const at = Object.fromEntries(s.x.map((x, j) => [x, j]));
        const value = (y) => (y in at && !thin.has(y) && s.y[at[y]] !== null ? s.y[at[y]] : null);
        traces.push({
          type: 'scatter', mode: 'lines+markers', name: s.name, x: span, y: span.map((y) => (value(y) === null ? null : value(y) / sc.div)),
          customdata: span.map((y) => [withUnit(value(y), d.unit), y in at ? int.format(s.records[at[y]]) : '0']),
          line: { width: 2, color }, connectgaps: false,
          marker: { size: 9, color, line: { width: 2, color: '#ffffff' } },
          hovertemplate: (single ? '' : '<b>' + esc(s.name) + '</b>  ') + '%{customdata[0]}<br><span style="color:' + T.muted + '">from %{customdata[1]} records</span><extra></extra>',
        });
      });
      if (single && thin.size) {
        const s = d.series[0];
        const pts = s.x.map((x, j) => [x, s.y[j], s.records[j]]).filter(([x, v]) => thin.has(x) && v !== null);
        traces.push({
          type: 'scatter', mode: 'markers', name: 'Little data loaded', x: pts.map((p) => p[0]), y: pts.map((p) => p[1] / sc.div),
          customdata: pts.map((p) => [withUnit(p[1], d.unit), int.format(p[2])]),
          marker: { size: 9, color: '#ffffff', line: { width: 2, color: OTHER } },
          hovertemplate: '%{customdata[0]}<br><span style="color:' + T.muted + '">only %{customdata[1]} records loaded, so not comparable</span><extra></extra>',
        });
      }
      const rows = [];
      d.series.forEach((s) => s.x.forEach((x, i) => rows.push([s.name, x, s.y[i], s.records[i]])));
      draw('chart-ts', traces, {
        xaxis: { dtick: 1, tickformat: 'd', showgrid: false, range: [span[0] - 0.4, span[span.length - 1] + 0.4] },
        yaxis: { title: { text: (sc.word ? sc.word + ' ' : '') + d.unit }, rangemode: 'tozero', tickformat: ',~r' },
        hovermode: single ? 'closest' : 'x unified', showlegend: !single,
      }, 'trend-' + d.metric, { header: ['series', 'year', d.short + ' (' + d.unit + ')', 'records'], rows });

      // The answer, using only years with enough data.
      let insight = '';
      const good = (s) => s.x.map((x, i) => [x, s.y[i]]).filter(([x, v]) => v !== null && !thin.has(x));
      if (single) {
        const g = good(d.series[0]);
        if (g.length >= 2) {
          const [[y1, v1], [y2, v2]] = [g[0], g[g.length - 1]];
          const change = v1 ? ((v2 - v1) / v1) * 100 : null;
          const dir = change === null ? 'changed' : change < -1 ? 'fell <b>' + pct(Math.abs(change)) + '</b>'
            : change > 1 ? 'rose <b>' + pct(change) + '</b>' : 'stayed about the same';
          insight = 'Between ' + y1 + ' and ' + y2 + ', ' + lc(esc(d.short)) + ' ' + dir + ', from ' + esc(withUnit(v1, d.unit)) + ' to ' + esc(withUnit(v2, d.unit)) + '.';
        } else if (g.length === 1) {
          insight = 'In ' + g[0][0] + ': <b>' + esc(withUnit(g[0][1], d.unit)) + '</b>. Choose more years to see a trend.';
        }
      } else {
        const years = d.series.flatMap((s) => good(s).map(([x]) => x));
        if (years.length) {
          const last = Math.max(...years);
          const at = d.series.map((s) => [s.name, (good(s).find(([x]) => x === last) || [])[1]])
            .filter(([, v]) => v != null).sort((a, b) => b[1] - a[1]);
          if (at.length) insight = 'In ' + last + ', <b>' + esc(at[0][0]) + '</b> had the most ' + lc(esc(d.short)) + ': ' + esc(withUnit(at[0][1], d.unit)) + '.';
        }
      }
      setCard('chart-ts', {
        title: 'How has ' + lc(d.short) + ' changed over the years?',
        sub: (d.kind === 'rate' ? 'A rate, so years compare fairly even when some data is missing. ' : '') + 'Hover over a point for the exact value.',
        insight,
        foot: [thinNote(thin, d.records_by_year).replace('Hollow or pale marks', 'Grey hollow dots'),
          missingYears.length ? 'Gaps: no data loaded for ' + missingYears.join(', ') + '.' : ''].filter(Boolean).join(' '),
        warn: thin.size > 0,
      });
    } catch (e) { message('chart-ts', 'Could not load chart: ' + e.message); }
  }

  // ---------- 2. Who emits the most ----------
  async function renderBar() {
    message('chart-bar', 'Loading…');
    try {
      const year = yearInRange('bar-year');
      const d = await getJSON(U.bar, { metric: $('bar-metric').value, by: $('bar-by').value, year, limit: $('bar-limit').value });
      if (!d.labels.length) return message('chart-bar', 'No data for these filters.');
      const sc = scaleFor(Math.max(...d.values.filter((v) => v !== null).map(Math.abs)));
      const n = d.labels.length;
      $('chart-bar').style.height = Math.max(240, n * 34 + 70) + 'px';
      const values = d.values.slice().reverse(), records = d.records.slice().reverse();
      draw('chart-bar', [{
        type: 'bar', orientation: 'h',
        x: values.map((v) => (v === null ? null : v / sc.div)), y: d.labels.slice().reverse(),
        text: values.map((v) => words(v)), textposition: 'outside', cliponaxis: false,
        textfont: { color: T.ink2, size: 12 },
        customdata: values.map((v, i) => [withUnit(v, d.unit), int.format(records[i])]),
        marker: { color: PALETTE[0] },
        hovertemplate: '<b>%{y}</b><br>%{customdata[0]}<br><span style="color:' + T.muted + '">from %{customdata[1]} records</span><extra></extra>',
      }], {
        bargap: 0.42,
        xaxis: { title: { text: (sc.word ? sc.word + ' ' : '') + d.unit }, tickformat: ',~r', rangemode: 'tozero' },
        yaxis: { showgrid: false, tickfont: { color: T.ink, size: 13 } },
        margin: { r: 80 },
      }, 'ranking-' + d.by + '-' + d.metric, {
        header: ['rank', d.by, d.short + ' (' + d.unit + ')', 'records'],
        rows: d.labels.map((l, i) => [i + 1, l, d.values[i], d.records[i]]),
      });
      let insight = '';
      const [top, v] = [d.labels[0], d.values[0]];
      if (d.kind === 'total' && d.total) {
        const shown = (d.values.reduce((a, b) => a + (b || 0), 0) / d.total) * 100;
        insight = '<b>' + esc(top) + '</b> is first with ' + esc(withUnit(v, d.unit)) + ', ' + pct((v / d.total) * 100) + ' of the total from all ' +
          int.format(d.group_count) + ' ' + esc(d.noun) + '.' + (n > 1 && n < d.group_count ? ' Together, these ' + n + ' make up <b>' + pct(shown) + '</b>.' : '');
      } else if (d.reference && d.reference.value) {
        const diff = ((v - d.reference.value) / d.reference.value) * 100;
        insight = '<b>' + esc(top) + '</b> is highest at ' + esc(withUnit(v, d.unit)) + ', ' + pct(Math.abs(diff)) + (diff >= 0 ? ' above ' : ' below ') +
          esc(d.reference.label) + ' (' + esc(withUnit(d.reference.value, d.unit)) + ').';
      }
      setCard('chart-bar', {
        title: 'Top ' + n + ' ' + d.noun + ' by ' + lc(d.short),
        sub: yearText('bar-year') + ' · each bar is the ' + d.aggregation + '.',
        insight,
        foot: 'For differences from the average and a test of whether they are real, see <a href="' + U.comparePage + '">Compare &amp; rank</a>.',
      });
    } catch (e) { message('chart-bar', 'Could not load chart: ' + e.message); }
  }

  // ---------- 3. Typical or extreme ----------
  const POW_TEXT = { 0: '1', 1: '10', 2: '100', 3: '1,000', 4: '10K', 5: '100K', 6: '1M', 7: '10M', 8: '100M', 9: '1B' };
  function logTicks(xs) {
    const lo = Math.floor(Math.min(...xs)), hi = Math.ceil(Math.max(...xs));
    const vals = [];
    for (let k = lo; k <= hi; k++) vals.push(k);
    return { tickvals: vals, ticktext: vals.map((k) => POW_TEXT[k] || String(10 ** k)) };
  }
  async function renderDist() {
    message('chart-hist', 'Loading…'); message('chart-box', 'Loading…');
    try {
      const d = await getJSON(U.distribution, { metric: $('dist-metric').value, year: yearInRange('dist-year') });
      if (!d.values.length) { message('chart-hist', 'No data for these filters.'); return message('chart-box', 'No data for these filters.'); }
      const logOn = $('dist-log').checked;
      const shown = logOn ? d.values.filter((v) => v > 0) : d.values;
      if (!shown.length) { message('chart-hist', 'Every value is 0.'); return message('chart-box', 'Every value is 0.'); }
      const xs = logOn ? shown.map(Math.log10) : shown;
      draw('chart-hist', [{
        type: 'histogram', x: xs, nbinsx: 36, marker: { color: PALETTE[0], line: { color: T.surface, width: 1 } },
        hovertemplate: '%{y:,} units<extra></extra>',
      }], {
        bargap: 0.04,
        xaxis: merge({ title: { text: d.unit + (logOn ? ' (each step is 10× bigger)' : '') }, showgrid: false }, logOn ? logTicks(xs) : {}),
        yaxis: { title: { text: 'number of units' } },
      }, 'histogram-' + d.metric, { header: [d.short + ' (' + d.unit + ')'], rows: d.values.map((v) => [v]) });

      const sorted = d.values.slice().sort((a, b) => a - b);
      const median = quantile(sorted, 0.5), p90 = quantile(sorted, 0.9);
      let insight = 'A typical unit: <b>' + esc(withUnit(median, d.unit)) + '</b> (the middle value). The largest 10% are above ' + esc(withUnit(p90, d.unit)) + ' each.';
      if (d.kind === 'total') {
        const total = sorted.reduce((a, b) => a + b, 0);
        const top = sorted.slice(Math.floor(sorted.length * 0.9)).reduce((a, b) => a + b, 0);
        if (total > 0) insight += ' Those largest 10% produce <b>' + pct((top / total) * 100) + '</b> of the total.';
      }
      setCard('chart-hist', {
        sub: yearText('dist-year') + ' · ' + int.format(shown.length) + ' units. Each bar counts the units in one size range.', insight,
        foot: [d.missing ? int.format(d.missing) + ' records did not report a value and are left out (never counted as 0).' : '',
          logOn && d.zeros ? int.format(d.zeros) + ' zeros can’t be drawn on this scale; untick the box to include them.' : ''].filter(Boolean).join(' '),
      });

      const groups = Object.entries(d.groups);
      draw('chart-box', groups.map(([fuel, vals]) => ({
        type: 'box', name: fuel, y: logOn ? vals.filter((v) => v > 0) : vals, boxpoints: false,
        marker: { color: PALETTE[0] }, line: { width: 1.5, color: PALETTE[0] }, fillcolor: 'rgba(42,120,214,0.12)',
      })), {
        yaxis: { title: { text: d.unit }, type: logOn ? 'log' : 'linear', tickformat: '~s' },
        xaxis: { showgrid: false, tickfont: { color: T.ink, size: 12 } },
        margin: { b: 70 },
      }, 'by-fuel-' + d.metric, {
        header: ['fuel', 'units', 'typical (median)', 'middle half from', 'middle half to'],
        rows: groups.map(([fuel, vals]) => { const s = vals.slice().sort((a, b) => a - b); return [fuel, s.length, quantile(s, 0.5), quantile(s, 0.25), quantile(s, 0.75)]; }),
      });
      const medians = groups.map(([fuel, vals]) => [fuel, quantile(vals.slice().sort((a, b) => a - b), 0.5)]).sort((a, b) => b[1] - a[1]);
      if (medians.length > 1) {
        const [hi, lo] = [medians[0], medians[medians.length - 1]];
        setCard('chart-box', {
          insight: 'The typical <b>' + esc(hi[0]) + '</b> unit has the highest value (' + esc(withUnit(hi[1], d.unit)) + '); the typical <b>' + esc(lo[0]) +
            '</b> unit the lowest (' + esc(withUnit(lo[1], d.unit)) + ').',
          sub: 'The 6 most common fuels. The box holds the middle half of units; the line inside is the typical unit.',
        });
      }
    } catch (e) { message('chart-hist', 'Could not load chart: ' + e.message); message('chart-box', ''); }
  }

  // ---------- 4. What goes together ----------
  function strength(r) {
    const a = Math.abs(r);
    return a >= 0.8 ? 'Strong link' : a >= 0.5 ? 'Clear link' : a >= 0.3 ? 'Weak link' : 'Little or no link';
  }
  async function renderScatter() {
    message('chart-scatter', 'Loading…');
    try {
      const d = await getJSON(U.scatter, { x: $('sc-x').value, y: $('sc-y').value, year: yearInRange('sc-year') });
      const p = d.points;
      if (!p.x.length) return message('chart-scatter', 'No units reported both values for these filters.');
      // At most three fuel colours; everything else is "Other fuels" in grey (stays colour-blind safe).
      const counts = {};
      p.fuel.forEach((f) => { counts[f] = (counts[f] || 0) + 1; });
      const top = Object.keys(counts).sort((a, b) => counts[b] - counts[a]).slice(0, 3);
      const groups = {};
      p.fuel.forEach((fuel, i) => {
        const key = top.includes(fuel) ? fuel : 'Other fuels';
        groups[key] = groups[key] || { x: [], y: [], text: [] };
        groups[key].x.push(p.x[i]); groups[key].y.push(p.y[i]); groups[key].text.push(p.name[i]);
      });
      const order = [...top, 'Other fuels'].filter((k) => groups[k]);
      const type = p.x.length > 1500 ? 'scattergl' : 'scatter';
      const log = $('sc-log').checked ? 'log' : 'linear';
      draw('chart-scatter', order.map((key, i) => ({
        type, mode: 'markers', name: key, x: groups[key].x, y: groups[key].y, text: groups[key].text,
        marker: { size: 8, opacity: 0.7, color: key === 'Other fuels' ? OTHER : PALETTE[i], line: { width: 1, color: T.surface } },
        hovertemplate: '<b>%{text}</b><br>' + esc(d.x_meta.short) + ': %{x:,.4~g} ' + esc(d.x_meta.unit) +
          '<br>' + esc(d.y_meta.short) + ': %{y:,.4~g} ' + esc(d.y_meta.unit) + '<extra>' + esc(key) + '</extra>',
      })), {
        showlegend: true, hovermode: 'closest',
        xaxis: { title: { text: d.x_meta.short + ' (' + d.x_meta.unit + ')' }, type: log, tickformat: '~s' },
        yaxis: { title: { text: d.y_meta.short + ' (' + d.y_meta.unit + ')' }, type: log, tickformat: '~s' },
      }, 'scatter-' + d.x_meta.metric + '-vs-' + d.y_meta.metric, {
        header: ['unit and year', 'fuel', d.x_meta.short + ' (' + d.x_meta.unit + ')', d.y_meta.short + ' (' + d.y_meta.unit + ')'],
        rows: p.x.map((x, i) => [p.name[i], p.fuel[i], x, p.y[i]]),
      });
      let insight = '';
      if (d.r !== null) {
        const how = d.r >= 0 ? 'units with more ' + lc(esc(d.x_meta.short)) + ' also tend to have more ' + lc(esc(d.y_meta.short))
          : 'units with more ' + lc(esc(d.x_meta.short)) + ' tend to have less ' + lc(esc(d.y_meta.short));
        insight = '<b>' + strength(d.r) + '</b> (r = ' + d.r.toFixed(2) + '): ' + how + '.' + (Math.abs(d.r) >= 0.3 ? ' A link alone does not prove one causes the other.' : '');
      }
      setCard('chart-scatter', {
        title: 'Do ' + lc(d.y_meta.short) + ' and ' + lc(d.x_meta.short) + ' rise together?',
        sub: yearText('sc-year') + ' · ' + int.format(d.count) + ' units, one dot each. r runs from −1 to 1; near 1 means they rise together.',
        insight, foot: d.left_out ? int.format(d.left_out) + ' records missing one of the two values are left out.' : '',
      });
    } catch (e) { message('chart-scatter', 'Could not load chart: ' + e.message); }
  }

  async function renderHeat() {
    message('chart-heat', 'Loading…');
    try {
      const d = await getJSON(U.correlation, { year: yearInRange('heat-year') });
      if (!d.matrix) return message('chart-heat', 'Not enough complete records to compare measurements.');
      draw('chart-heat', [{
        type: 'heatmap', z: d.matrix, x: d.labels, y: d.labels, zmin: -1, zmax: 1, colorscale: DIVERGING,
        xgap: 2, ygap: 2, texttemplate: '%{z:.2f}', textfont: { size: 13 },
        colorbar: { title: { text: 'link (r)', font: { size: 12 } }, thickness: 12, outlinewidth: 0, tickvals: [-1, 0, 1], ticktext: ['−1 opposite', '0 none', '1 together'] },
        hovertemplate: '<b>%{y}</b> and <b>%{x}</b><br>r = %{z:.2f}<extra></extra>',
      }], {
        xaxis: { showgrid: false, tickangle: -20, tickfont: { color: T.ink, size: 12 } },
        yaxis: { showgrid: false, autorange: 'reversed', tickfont: { color: T.ink, size: 12 } },
        margin: { l: 150, b: 90 },
      }, 'how-measurements-go-together', { header: ['', ...d.labels], rows: d.labels.map((l, i) => [l, ...d.matrix[i]]) });
      const pairs = [];
      d.labels.forEach((a, i) => d.labels.forEach((b, j) => { if (j > i && d.matrix[i][j] !== null) pairs.push([a, b, d.matrix[i][j]]); }));
      pairs.sort((p, q) => Math.abs(q[2]) - Math.abs(p[2]));
      if (pairs.length) {
        const [s, w] = [pairs[0], pairs[pairs.length - 1]];
        setCard('chart-heat', {
          insight: 'Strongest link: <b>' + esc(s[0]) + '</b> and <b>' + esc(s[1]) + '</b> (r = ' + s[2].toFixed(2) + '). Weakest: ' +
            esc(w[0]) + ' and ' + esc(w[1]) + ' (r = ' + w[2].toFixed(2) + ').',
          foot: 'Based on ' + int.format(d.count) + ' records that reported every measurement' + (d.left_out ? '; ' + int.format(d.left_out) + ' with a missing value are left out' : '') + '.',
        });
      }
    } catch (e) { message('chart-heat', 'Could not load chart: ' + e.message); }
  }
  function renderRelate() { renderScatter(); renderHeat(); }

  // ---------- 5. Where ----------
  async function renderMap() {
    message('chart-map', 'Loading…');
    try {
      const d = await getJSON(U.map, { metric: $('map-metric').value, year: yearInRange('map-year') });
      const p = d.points;
      if (!p.value.length) return message('chart-map', 'No power plants with a location and a value for these filters.');
      const max = Math.max(...p.value.map(Math.abs)) || 1;
      const idx = p.value.map((_, i) => i).sort((a, b) => p.value[b] - p.value[a]); // big first, small drawn on top
      const pick = (arr) => idx.map((i) => arr[i]);
      draw('chart-map', [{
        type: 'scattergeo', locationmode: 'USA-states', lat: pick(p.lat), lon: pick(p.lon), text: pick(p.name),
        customdata: idx.map((i) => [withUnit(p.value[i], d.unit), p.rank[i]]),
        marker: {
          size: pick(p.value).map((v) => 5 + 28 * Math.sqrt(Math.abs(v) / max)),
          color: pick(p.value), colorscale: SEQUENTIAL, cmin: 0, opacity: 0.85, line: { width: 1, color: T.surface },
          colorbar: { title: { text: d.unit, font: { size: 12 } }, thickness: 12, outlinewidth: 0, tickformat: '~s', len: 0.7 },
        },
        hovertemplate: '<b>%{text}</b><br>%{customdata[0]}<br><span style="color:' + T.muted + '">rank %{customdata[1]}</span><extra></extra>',
      }], {
        geo: {
          scope: 'usa', projection: { type: 'albers usa' }, showland: true, landcolor: '#f3f5f8', subunitcolor: '#d6dce3',
          countrycolor: '#d6dce3', showlakes: false, bgcolor: T.surface, framewidth: 0,
        },
        margin: { t: 0, r: 0, b: 0, l: 0 },
      }, 'map-' + d.metric, {
        header: ['power plant', 'latitude', 'longitude', d.short + ' (' + d.unit + ')', 'rank'],
        rows: p.name.map((n, i) => [n, p.lat[i], p.lon[i], p.value[i], p.rank[i]]),
      });
      const top = idx[0];
      let insight = 'Largest: <b>' + esc(p.name[top]) + '</b> with ' + esc(withUnit(p.value[top], d.unit)) + '.';
      if (d.kind === 'total' && p.value.length > 10) {
        const total = p.value.reduce((a, b) => a + b, 0);
        const top10 = idx.slice(0, 10).reduce((a, i) => a + p.value[i], 0);
        insight += ' The 10 largest of ' + int.format(p.value.length) + ' plants produce <b>' + pct((top10 / total) * 100) + '</b> of the total.';
      }
      setCard('chart-map', {
        title: d.kind === 'total' ? 'Where are the largest sources of ' + lc(d.short) + '?' : 'Where is ' + lc(d.short) + ' highest?',
        sub: yearText('map-year') + ' · one circle per power plant: bigger and darker means more. Hover for the name.',
        insight, foot: d.no_location ? int.format(d.no_location) + ' plants have no location on record and are not drawn.' : '',
      });
    } catch (e) { message('chart-map', 'Could not load chart: ' + e.message); }
  }

  // ---------- 6. What harm could it cause (TRACI) ----------
  async function renderTraci() {
    const box = $('traci-cards');
    box.innerHTML = '<div class="viz-empty">Loading…</div>';
    try {
      const d = await getJSON(U.traci, {});
      box.innerHTML = '';
      if (!d.years.length || !d.categories.length) {
        box.innerHTML = '<div class="viz-empty">' + (d.categories.length ? 'No data for these filters.' : 'No TRACI factors are stored.') + '</div>';
        return;
      }
      const byYear = Object.fromEntries(d.years.map((y, i) => [y, d.records[i]]));
      const thin = thinYears(byYear);
      $('traci-intro').innerHTML = 'EPA\'s TRACI ' + esc(d.version) + ' turns tons of pollution into four possible effects on people and the environment, ' +
        'each in its own unit. These are <b>potential</b> impacts for comparing sources, not measured harm. ' +
        'Full method and a worked example: <a href="' + U.impactsPage + '">TRACI impacts page</a>.' +
        (thin.size ? ' <span style="color:#9a4a0c">' + esc(thinNote(thin, byYear)) + '</span>' : '');
      const tpl = $('card-template').innerHTML;
      d.categories.forEach((c) => {
        const id = 'chart-traci-' + c.key;
        box.insertAdjacentHTML('beforeend', tpl.split('__ID__').join(id));
        c.unit = chem(c.unit);
        const sc = scaleFor(Math.max(...c.values.filter((v) => v !== null).map(Math.abs)));
        draw(id, [{
          type: 'bar', x: d.years.map(String), y: c.values.map((v) => (v === null ? null : v / sc.div)),
          marker: { color: d.years.map((y) => (thin.has(y) ? THIN : PALETTE[0])) },
          customdata: d.years.map((y, i) => [withUnit(c.values[i], c.unit), sig(c.per_mwh[i], 3) + ' ' + c.unit + ' per MWh', int.format(c.left_out[i])]),
          hovertemplate: '<b>%{x}</b><br>%{customdata[0]}<br>%{customdata[1]}<br><span style="color:' + T.muted + '">%{customdata[2]} records left out (a pollutant not reported)</span><extra></extra>',
        }], {
          bargap: d.years.length > 4 ? 0.35 : 0.55,
          xaxis: { showgrid: false, type: 'category' },
          yaxis: { title: { text: (sc.word ? sc.word + ' ' : '') + c.unit }, tickformat: ',~r', rangemode: 'tozero' },
        }, 'traci-' + c.key, {
          header: ['year', c.label + ' (' + c.unit + ')', c.unit + ' per MWh', 'records left out', 'formula', 'TRACI version'],
          rows: d.years.map((y, i) => [y, c.values[i], c.per_mwh[i], c.left_out[i], c.formula, d.version]),
        });
        const good = d.years.map((y, i) => [y, c.values[i], c.per_mwh[i]]).filter(([y, v]) => v !== null && !thin.has(y));
        let insight = '';
        if (good.length) {
          const [yl, vl, rl] = good[good.length - 1];
          insight = 'In ' + yl + ': <b>' + esc(withUnit(vl, c.unit)) + '</b>, or ' + esc(sig(rl, 3)) + ' ' + esc(c.unit) + ' per MWh of electricity.';
          if (good.length > 1 && good[0][2] && rl !== null) {
            const change = ((rl - good[0][2]) / good[0][2]) * 100;
            insight += ' Per MWh, that is ' + (change < -1 ? pct(Math.abs(change)) + ' lower' : change > 1 ? pct(change) + ' higher' : 'about the same') + ' than in ' + good[0][0] + '.';
          }
        }
        setCard(id, { title: c.label, sub: c.unit + ' · ' + c.formula, insight });
      });
    } catch (e) { box.innerHTML = '<div class="viz-empty">Could not load charts: ' + esc(e.message) + '</div>'; }
  }

  // ---------- tabs, filters, wiring ----------
  const renderers = { trends: renderTrends, compare: renderBar, dist: renderDist, relate: renderRelate, map: renderMap, traci: renderTraci };
  const rendered = new Set();
  let active = 'trends';
  function ensure(key) {
    if (!rendered.has(key)) { rendered.add(key); renderers[key](); return; }
    document.querySelectorAll('#pane-' + key + ' .js-plotly-plot').forEach((el) => Plotly.Plots.resize(el));
  }
  document.querySelectorAll('[data-viz]').forEach((btn) => {
    btn.addEventListener('shown.bs.tab', () => { active = btn.dataset.viz; ensure(active); });
  });
  function refresh() { saveFiltersInAddress(); renderKpis(); rendered.clear(); ensure(active); }
  $('f-apply').addEventListener('click', refresh);
  $('f-reset').addEventListener('click', () => { FILTERS.forEach(([, id]) => { $(id).value = ''; }); refresh(); });
  $('f-copy').addEventListener('click', () => {
    saveFiltersInAddress();
    const btn = $('f-copy');
    const done = () => { btn.textContent = 'Link copied'; setTimeout(() => { btn.textContent = 'Copy link'; }, 1800); };
    if (navigator.clipboard) navigator.clipboard.writeText(window.location.href).then(done, () => window.prompt('Copy this link:', window.location.href));
    else window.prompt('Copy this link:', window.location.href);
  });
  ['ts-metric', 'ts-group'].forEach((id) => $(id).addEventListener('change', renderTrends));
  ['bar-metric', 'bar-by', 'bar-year', 'bar-limit'].forEach((id) => $(id).addEventListener('change', renderBar));
  ['dist-metric', 'dist-year', 'dist-log'].forEach((id) => $(id).addEventListener('change', renderDist));
  ['sc-x', 'sc-y', 'sc-year', 'sc-log'].forEach((id) => $(id).addEventListener('change', renderScatter));
  $('heat-year').addEventListener('change', renderHeat);
  ['map-metric', 'map-year'].forEach((id) => $(id).addEventListener('change', renderMap));

  filtersFromAddress();
  renderKpis();
  ensure('trends');
})();
