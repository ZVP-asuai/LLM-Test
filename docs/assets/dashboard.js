/* GPU LAB — интерактивная панель (MASTER TASK п. 16).
   Все показатели — из docs/data/dashboard.json (его собирает harness/update_dashboard.py из JSON результатов);
   при открытии страницы с диска те же данные подключены скриптом dashboard-data.js. Внешних библиотек и CDN нет:
   графики — SVG, нарисованный здесь. Отсутствующие измерения показываются как «—» и ничем не заменяются. */
(function () {
  'use strict';

  var el = function (id) { return document.getElementById(id); };
  var esc = function (s) { return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, function (c) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var has = function (v) { return v !== null && v !== undefined && !(typeof v === 'number' && isNaN(v)); };
  var num = function (v, d) { return has(v) ? Number(v).toLocaleString('ru-RU', { maximumFractionDigits: d === undefined ? 1 : d }) : null; };
  var MINUS = '−';
  var MISSING = '<span class="missing" title="Не измерялось или не записано — значение не выводится">—</span>';
  var val = function (v, d, unit) { var n = num(v, d); return n === null ? MISSING : n + (unit ? ' <em>' + unit + '</em>' : ''); };
  var txt = function (s) { return has(s) && s !== '' ? esc(s) : MISSING; };
  var pct = function (v) { return has(v) ? (v > 0 ? '+' : v < 0 ? MINUS : '') + num(Math.abs(v), 1) + ' %' : MISSING; };
  var kctx = function (w) { return has(w) ? num(w / 1024, 0) + 'K' : MISSING; };
  var rangeOf = function (m, d) { return m && has(m.min) && has(m.max) ? num(m.min, d) + MINUS + num(m.max, d) : MISSING; };

  var COLOR = { A: '#69d8e8', B: '#7899ff', C: '#7bd6ad', gain: '#7bd6ad', loss: '#ff7a8a', neutral: '#8e9db5' };
  var CONTROL = '#55657f';
  var STATUS_RU = { validated: 'валидировано', exploratory: 'предварительно', failed: 'сбой', history: 'история', gain: 'прирост',
    loss: 'ухудшение', neutral: 'в пределах 3 %', control: 'повтор контроля', blocked: 'блокер', incomplete: 'не завершено',
    pass: 'подтверждено', running: 'выполняется', pending: 'запланировано', rejected: 'отклонено', not_applicable: 'неприменимо' };
  var VERDICT_NOTE = { gain: 'прирост медианы prefill или decode не ниже 3 % без ухудшения по остальным метрикам',
    loss: 'ухудшение хотя бы по одной метрике', neutral: 'изменение в пределах 3 %' };

  function pill(kind, text, title) {
    return '<span class="pill ' + esc(kind) + '"' + (title ? ' title="' + esc(title) + '"' : '') + '>' +
      esc(text || STATUS_RU[kind] || kind) + '</span>';
  }
  function dclass(s) { return s === 'gain' ? 'd-gain' : s === 'loss' ? 'd-loss' : 'd-neutral'; }
  function dcell(e) {                                                     // отклонение варианта от контроля, %; в подсказке — медианы
    if (!e) { return MISSING; }
    var s = e.status_strict || e.status;
    return '<span class="' + dclass(s) + '" title="контроль ' + num(e.control_median, 2) + ' → вариант ' + num(e.variant_median, 2) +
      (e.separated ? '; все повторы варианта за пределами разброса контроля' : '') + '">' + pct(e.delta_pct) + '</span>';
  }

  /* ---------- метрики ---------------------------------------------------------------------------------------------- */
  var METRICS = [
    { key: 'prefill', label: 'Prefill', unit: 'ток/с', m: function (c) { return c.metrics.prefill_tok_s; } },
    { key: 'decode', label: 'Decode', unit: 'ток/с', m: function (c) { return c.metrics.decode_tok_s; } },
    { key: 'ttft', label: 'TTFT', unit: 'с', m: function (c) { return c.metrics.ttft_s; } },
    { key: 'total', label: 'Время запроса', unit: 'с', m: function (c) { return c.metrics.total_s; } },
    { key: 'temp', label: 'Температура ядра', unit: '°C', m: function (c) { return { median: c.metrics.core_temp_c }; } },
    { key: 'power', label: 'Потребление', unit: 'Вт', m: function (c) { return { median: c.metrics.power_w }; } },
    { key: 'energy', label: 'Энергия на 1000 токенов ответа', unit: 'Дж', m: function (c) { return { median: c.metrics.energy_j_per_1k_output_tokens }; } },
    { key: 'vram', label: 'Пик VRAM', unit: 'МиБ', m: function (c) { return { median: c.metrics.vram_peak_mib }; } }
  ];
  var VAR_METRIC = { prefill: 'prefill_tok_s', decode: 'decode_tok_s', ttft: 'ttft_s', total: 'total_s' };
  function metric(key) { return METRICS.filter(function (x) { return x.key === key; })[0] || METRICS[0]; }

  /* ---------- записи: ячейки baseline, варианты (по окну), прежние запуски -------------------------------------------- */
  var MODES = {};                                                         // mode → {letter, label}
  var ALL = [];
  function records(d) {
    var out = [];
    (d.cells || []).forEach(function (c) {
      MODES[c.mode] = { letter: c.letter, label: c.label };
      out.push({ kind: 'cell', cell: c, date: c.date, run: c.run, id: c.id, model: c.model, quant: c.quant, engine: c.engine, driver: c.driver,
        mode: c.mode, letter: c.letter, gpu: c.label || c.mode, window_tokens: c.window_tokens, category: null,
        status: c.history ? 'history' : c.status, commit: c.commit, source: c.source });
    });
    (d.variants || []).forEach(function (v) {
      (v.cells || []).forEach(function (vc) {
        var info = MODES[vc.mode] || {};
        out.push({ kind: 'variant', variant: v, vc: vc, date: String(v.started || '').slice(0, 10), run: v.run, id: v.id, model: v.model, quant: v.quant,
          engine: v.engine, driver: v.driver, mode: vc.mode, letter: info.letter || vc.mode, gpu: info.label || vc.mode,
          window_tokens: vc.window_tokens, category: v.category, status: v.effective === false ? 'control' : (v.verdict_strict || v.verdict),
          commit: v.commit, source: v.source });
      });
    });
    (d.legacy_runs || []).forEach(function (x) {
      out.push({ kind: 'legacy', legacy: x, date: x.date, run: x.id, id: x.id, model: (x.model || {}).name, quant: (x.model || {}).variant,
        engine: (x.engine || {}).name, driver: null, mode: null, letter: null, gpu: (x.hardware || {}).gpu, window_tokens: null, category: null,
        status: x.status, commit: null, source: x.raw_result });
    });
    return out;
  }

  /* ---------- фильтры ---------------------------------------------------------------------------------------------- */
  var FILTERS = [
    { key: 'model', label: 'Модель' },
    { key: 'quant', label: 'Квантование' },
    { key: 'engine', label: 'Движок' },
    { key: 'mode', label: 'GPU / конфигурация', text: function (v) { return (MODES[v] || {}).label || v; } },
    { key: 'window_tokens', label: 'Контекст', text: function (v) { return kctx(parseFloat(v)); }, sort: parseFloat },
    { key: 'driver', label: 'Драйвер' },
    { key: 'status', label: 'Статус', text: function (v) { return STATUS_RU[v] || v; } },
    { key: 'category', label: 'Патч / вариант', variantsOnly: true },
    { key: 'run', label: 'Run' }
  ];
  var state = { f: {}, metric: 'decode', variant: null };
  var DATA = null, repo = null;
  function fval(v) { return v === null || v === undefined ? 'null' : String(v); }
  function matches(r) {
    return FILTERS.every(function (f) {
      var want = state.f[f.key];
      if (want === undefined || want === '*' || want === '') { return true; }
      if (f.key === 'category') { return r.kind === 'variant' && fval(r.category) === want; }
      return fval(r[f.key]) === want;
    });
  }
  function renderFilters() {
    el('filters').innerHTML = FILTERS.map(function (f) {
      var counts = {};
      ALL.forEach(function (r) {
        if (f.variantsOnly && r.kind !== 'variant') { return; }
        var k = fval(r[f.key]);
        counts[k] = (counts[k] || 0) + 1;
      });
      var sv = function (k) { var v = f.sort ? f.sort(k) : k; return has(v) ? v : Infinity; };   // «не записано» — в конце списка
      var keys = Object.keys(counts).sort(f.sort ? function (a, b) { return sv(a) - sv(b); } : function (a, b) { return a.localeCompare(b); });
      var opts = keys.map(function (k) {
        var label = (k === 'null' ? 'не записано' : (f.text ? f.text(sv(k)) : k)) + ' (' + counts[k] + ')';
        return '<option value="' + esc(k) + '"' + (fval(state.f[f.key]) === k ? ' selected' : '') + '>' + esc(label) + '</option>';
      });
      return '<div class="filter"><label for="f-' + f.key + '">' + esc(f.label) + '</label><select id="f-' + f.key + '" data-key="' + f.key + '">' +
        '<option value="*">все (' + ALL.length + ')</option>' + opts.join('') + '</select></div>';
    }).join('');
    Array.prototype.forEach.call(el('filters').querySelectorAll('select'), function (s) {
      s.onchange = function () { state.f[s.getAttribute('data-key')] = s.value; renderAll(); };
    });
  }

  /* ---------- графики ----------------------------------------------------------------------------------------------- */
  function bars(items, unit) {
    // items: [{label, sub, value, lo, hi, color, title}]; ось всегда от нуля; усы — min…max тёплых повторов
    var W = 760, H = 250, padL = 58, padR = 20, padT = 26, padB = 46;
    if (!items.some(function (x) { return has(x.value); })) { return '<div class="empty">Нет измерений по выбранным условиям.</div>'; }
    var top = Math.max.apply(null, items.map(function (x) { return Math.max(has(x.hi) ? x.hi : 0, has(x.value) ? x.value : 0); })) * 1.15 || 1;
    var plotW = W - padL - padR, plotH = H - padT - padB, n = items.length, slot = plotW / n, bw = Math.min(slot * 0.55, 70);
    function y(v) { return padT + plotH - (v / top) * plotH; }
    var s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(unit) + '">';
    for (var g = 0; g <= 4; g++) {
      var gy = padT + plotH * g / 4, gv = top * (1 - g / 4);
      s += '<line x1="' + padL + '" x2="' + (W - padR) + '" y1="' + gy + '" y2="' + gy + '" stroke="#202c40"/>' +
        '<text x="' + (padL - 8) + '" y="' + (gy + 4) + '" text-anchor="end">' + num(gv, 0) + '</text>';
    }
    items.forEach(function (x, i) {
      var cx = padL + slot * (i + 0.5), base = padT + plotH;
      if (!has(x.value)) {
        s += '<text x="' + cx + '" y="' + (base - 8) + '" text-anchor="middle" class="v">—</text>';
      } else {
        var yv = y(x.value);
        s += '<rect x="' + (cx - bw / 2) + '" y="' + yv + '" width="' + bw + '" height="' + (base - yv) + '" rx="5" fill="' + x.color + '">' +
          '<title>' + esc(x.title || '') + '</title></rect>';
        if (has(x.lo) && has(x.hi)) {
          s += '<line x1="' + cx + '" x2="' + cx + '" y1="' + y(x.hi) + '" y2="' + y(x.lo) + '" class="wl"/>' +
            '<line x1="' + (cx - 7) + '" x2="' + (cx + 7) + '" y1="' + y(x.hi) + '" y2="' + y(x.hi) + '" class="wl"/>' +
            '<line x1="' + (cx - 7) + '" x2="' + (cx + 7) + '" y1="' + y(x.lo) + '" y2="' + y(x.lo) + '" class="wl"/>';
        }
        s += '<text x="' + cx + '" y="' + (yv - 7) + '" text-anchor="middle" class="v">' + num(x.value, 1) + '</text>';
      }
      s += '<text x="' + cx + '" y="' + (H - 24) + '" text-anchor="middle">' + esc(x.label) + '</text>';
      if (x.sub) { s += '<text x="' + cx + '" y="' + (H - 9) + '" text-anchor="middle" fill="#75859f">' + esc(x.sub) + '</text>'; }
    });
    return s + '<text x="' + padL + '" y="14">' + esc(unit) + '</text></svg>';
  }
  function tabs(keys, current, target) {
    el(target).innerHTML = keys.map(function (x) {
      return '<button type="button" data-m="' + x.key + '"' + (x.key === current ? ' class="on"' : '') + '>' + esc(x.label) + '</button>';
    }).join('');
    Array.prototype.forEach.call(el(target).querySelectorAll('button'), function (b) {
      b.onclick = function () { state.metric = b.getAttribute('data-m'); renderAll(); };
    });
  }

  /* ---------- ссылки ------------------------------------------------------------------------------------------------ */
  function gh(path) {
    return repo && repo.url && path ? repo.url + '/blob/' + encodeURIComponent(repo.branch) + '/' +
      path.split('/').map(encodeURIComponent).join('/') : null;
  }
  function diff(commit) {
    if (!has(commit) || !repo || !repo.url) {
      return '<span class="missing" title="Файл ещё не закоммичен либо git был недоступен при сборке данных">не закоммичено</span>';
    }
    return '<a href="' + repo.url + '/commit/' + esc(commit) + '" target="_blank" rel="noopener">diff ' + esc(commit) + ' ↗</a>';
  }
  function srcLinks(path, commit) {
    var out = [];
    if (path) {
      out.push('<a href="../' + esc(path) + '" target="_blank" rel="noopener">JSON</a>');
      if (gh(path)) { out.push('<a href="' + gh(path) + '" target="_blank" rel="noopener">GitHub ↗</a>'); }
    }
    return out.concat(diff(commit)).join('<br>');
  }
  function files(r) {
    var out = [srcLinks(r.source, r.commit)], extra = [];
    if (r.kind === 'cell' && r.cell.raw) { extra.push('<a href="../' + esc(r.cell.raw) + '" target="_blank" rel="noopener">сырьё</a>'); }
    if (r.kind === 'cell' && r.cell.report) { extra.push('<a href="./' + esc(r.cell.report) + '">отчёт</a>'); }
    if (r.kind === 'legacy' && r.legacy.report) { extra.push('<a href="./' + esc(r.legacy.report) + '">отчёт</a>'); }
    return out.concat(extra).join('<br>');
  }

  /* ---------- разделы ----------------------------------------------------------------------------------------------- */
  function kv(label, v, d, unit, range) {
    return '<div class="kv"><span>' + label + '</span><b>' + val(v, d, unit) + '</b>' +
      (range && num(range.min, d) !== num(range.max, d) ? '<small>разброс ' + rangeOf(range, d) + '</small>' : '') + '</div>';
  }
  function changes(v) {
    var ch = v.changes || {}, out = [], one = function (kind, x) {
      var name = x.flag || x.key || x.name || JSON.stringify(x);
      out.push(kind + ' <code>' + esc(name) + '</code> ' + esc(x.old === null || x.old === undefined ? 'выкл.' : x.old) + ' → ' +
        esc(x.new === null || x.new === undefined ? 'выкл.' : x.new));
    };
    (ch.args || []).forEach(function (x) { one('', x); });
    (ch.env || []).forEach(function (x) { one('env', x); });
    (ch.config || []).forEach(function (x) { one('config', x); });
    (ch.engine || []).forEach(function (x) { one('движок', x); });
    return '<p class="changes">' + (out.length ? 'Изменение: ' + out.join('; ') : 'Изменений нет') + '</p>';
  }

  function renderCells() {
    var cells = ALL.filter(function (r) { return r.kind === 'cell' && matches(r); });
    el('cells-count').textContent = cells.length + ' из ' + ALL.filter(function (r) { return r.kind === 'cell'; }).length + ' ячеек baseline';
    el('kpis').innerHTML = cells.length ? '<div class="cards">' + cells.map(function (r) {
      var c = r.cell, m = c.metrics;
      return '<article class="card"><h3>' + esc(r.letter) + ' · ' + esc(r.gpu) + ' <small>· контекст ' + kctx(r.window_tokens) + '</small></h3>' +
        kv('Prefill', m.prefill_tok_s.median, 1, 'ток/с', m.prefill_tok_s) + kv('Decode', m.decode_tok_s.median, 1, 'ток/с', m.decode_tok_s) +
        kv('TTFT (первый ток)', m.ttft_s.median, 2, 'с') + kv('Время запроса', m.total_s.median, 1, 'с', m.total_s) +
        kv('Температура ядра', m.core_temp_c, 1, '°C') + kv('Потребление', m.power_w, 0, 'Вт') + kv('Пик VRAM', m.vram_peak_mib, 0, 'МиБ') +
        kv('Приёмка черновика', m.draft_accept_pct, 1, '%') + kv('Попадание в кэш экспертов', m.expert_hit_pct, 1, '%') +
        kv('Холодный старт', c.cold_start_s, 1, 'с') + '</div><p class="note">' + esc(r.id) + ' · тёплых повторов ' + esc(c.reps_valid) +
        ' из ' + esc(c.reps_warm) + ' · ' + pill(r.status) + '</p></article>';
    }).join('') + '</div>' : '<div class="empty">По выбранным условиям ячеек baseline нет.</div>';
    var mt = metric(state.metric);
    tabs(METRICS, mt.key, 'chart-tabs');
    el('chart-title').textContent = mt.label + ' — baseline по выбранным условиям';
    el('chart').innerHTML = bars(cells.map(function (r) {
      var m = mt.m(r.cell);
      return { label: esc(r.letter), sub: kctx(r.window_tokens), value: m.median, lo: m.min, hi: m.max, color: COLOR[r.letter] || '#8e9db5', title: r.id };
    }), mt.unit);
    el('chart-legend').innerHTML = Object.keys(COLOR).filter(function (k) { return cells.some(function (r) { return r.letter === k; }); })
      .map(function (k) { return '<span><i style="background:' + COLOR[k] + '"></i>' + esc(k) + ' — ' + esc((MODES[cells.filter(function (r) { return r.letter === k; })[0].mode] || {}).label || '') + '</span>'; }).join('') +
      '<span>столбик — медиана тёплых повторов, усы — min…max; ось от нуля</span>' + (mt.unit ? '<span>' + esc(mt.unit) + '</span>' : '');
    el('cells-table').querySelector('tbody').innerHTML = cells.map(function (r) {
      var c = r.cell, m = c.metrics;
      return '<tr><td>' + esc(r.letter) + '</td><td>' + esc(r.gpu) + '</td><td>' + kctx(r.window_tokens) + '<br><span class="none">промпт ' +
        val(c.prompt_tokens, 0, 'ток.') + '</span></td><td class="num">' + val(m.prefill_tok_s.median) + '<br><span class="none">' + rangeOf(m.prefill_tok_s) +
        '</span></td><td class="num">' + val(m.decode_tok_s.median) + '<br><span class="none">' + rangeOf(m.decode_tok_s) + '</span></td><td class="num">' +
        val(m.ttft_s.median, 2) + '</td><td class="num">' + val(m.total_s.median) + '</td><td class="num">' + val(m.core_temp_c) + '</td><td class="num">' +
        val(m.power_w, 0) + '</td><td class="num">' + val(m.energy_j_per_1k_output_tokens, 0) + '</td><td class="num">' + val(m.vram_peak_mib, 0) +
        '</td><td class="num">' + val(m.draft_accept_pct) + '</td><td class="num">' + val(c.cold_start_s) + '</td><td>' + pill(r.status) + '<br><span class="none">' +
        esc(c.reps_valid) + ' из ' + esc(c.reps_warm) + '</span></td><td>' + files(r) + '</td></tr>';
    }).join('') || '<tr><td colspan="14" class="none">По выбранным условиям ячеек нет.</td></tr>';
  }

  function winRow(r) {
    var c = r.vc;
    return '<tr><td>' + kctx(r.window_tokens) + '</td><td class="num">' + esc(c.variant_valid) + ' / ' + esc(c.control_valid) + '</td><td class="num">' +
      dcell(c.prefill_tok_s) + '</td><td class="num">' + dcell(c.decode_tok_s) + '</td><td class="num">' + dcell(c.ttft_s) + '</td><td class="num">' +
      dcell(c.total_s) + '</td><td class="num">' + val(c.decode_tok_s ? c.decode_tok_s.noise_pct : null, 2, '%') + '</td><td class="num">' +
      (c.answers ? esc(c.answers.identical) + ' / ' + esc(c.answers.different) : MISSING) + '</td><td>' + pill(c.verdict_strict || c.verdict) + '</td></tr>';
  }

  function renderVariants() {
    var byId = {}, order = [];
    ALL.filter(function (r) { return r.kind === 'variant' && matches(r); }).forEach(function (r) {
      if (!byId[r.id]) { byId[r.id] = { v: r.variant, rows: [] }; order.push(r.id); }
      byId[r.id].rows.push(r);
    });
    el('variants-count').textContent = order.length + ' из ' + ALL.filter(function (r) { return r.kind === 'variant'; }).length + ' вариантов';
    if (!order.length) { el('variants').innerHTML = '<div class="empty">По выбранным условиям вариантов нет.</div>'; return; }
    var pick = state.variant && byId[state.variant] ? state.variant : order[0];
    var sel = '<div class="filter" style="max-width:440px;margin-top:14px"><label for="v-pick">Вариант для графика «до / после»</label><select id="v-pick">' +
      order.map(function (id) { return '<option value="' + esc(id) + '"' + (id === pick ? ' selected' : '') + '>' + esc(id) + '</option>'; }).join('') + '</select></div>';
    var cards = order.map(function (id) {
      var g = byId[id], v = g.v, kind = v.effective === false ? 'control' : v.verdict;
      return '<article class="card"><h3><code>' + esc(id) + '</code> · ' + esc(g.rows[0].gpu) + ' <small>· ' + esc(v.category) + '</small> · ' +
        pill(kind, null, VERDICT_NOTE[v.verdict]) + (v.verdict_strict && v.verdict_strict !== v.verdict ?
        ' <span class="none">строгий итог</span> ' + pill(v.verdict_strict, null, VERDICT_NOTE[v.verdict_strict]) : '') + '</h3>' +
        '<p class="hyp">' + esc(v.hypothesis) + '</p>' + changes(v) +
        '<table><thead><tr><th>Окно</th><th>Повторов (вариант / контроль)</th><th>Prefill</th><th>Decode</th><th>TTFT</th><th>Запрос</th>' +
        '<th>Разброс decode контроля</th><th>Ответы (те же / иные)</th><th>Итог</th></tr></thead><tbody>' +
        g.rows.map(winRow).join('') + '</tbody></table>' +
        '<p class="note">Контроль: <code>' + esc(v.control_run) + '</code> · сверка: ' + srcLinks(v.source, v.commit).replace(/>JSON</, '>compare JSON</') +
        (v.readme ? ' · <a href="../' + esc(v.readme) + '">README</a>' : '') + '</p></article>';
    }).join('');
    var g = byId[pick], mt = metric(VAR_METRIC[state.metric] ? state.metric : 'decode');
    var chart = '<article class="chart-card"><h3>' + esc(pick) + ': ' + mt.label + ' — контроль и вариант по окнам (' + esc(mt.unit) + ')</h3>' +
      '<div class="chart-tabs" id="vtabs"></div><div class="chart">' +
      bars([].concat.apply([], g.rows.map(function (r) {
        var e = r.vc[VAR_METRIC[mt.key]], color = g.v.effective === false ? CONTROL : (COLOR[g.v.verdict_strict || g.v.verdict] || '#8e9db5');
        return [{ label: 'контроль', sub: kctx(r.window_tokens), value: e.control_median, lo: e.control_min, hi: e.control_max, color: CONTROL, title: 'контроль, min…max' },
                { label: 'вариант', sub: kctx(r.window_tokens), value: e.variant_median, color: color, title: pick }];
      })), mt.unit) + '<div class="legend"><span><i style="background:' + CONTROL + '"></i>контроль (усы — min…max повтора контроля)</span>' +
      '<span><i style="background:' + (COLOR[g.v.verdict_strict || g.v.verdict] || '#8e9db5') + '"></i>вариант (медиана)</span></div></div></article>';
    el('variants').innerHTML = sel + cards + chart;
    el('v-pick').onchange = function () { state.variant = el('v-pick').value; renderAll(); };
    tabs(METRICS.filter(function (x) { return VAR_METRIC[x.key]; }), mt.key, 'vtabs');
  }

  function renderQuality(d) {
    var q = d.quality;
    if (!q || !q.modes) { el('quality').innerHTML = '<div class="empty">Набор качества для этой кампании не записан.</div>'; return; }
    var letters = q.modes.map(function (m) { return m.letter; });
    var matrix = (q.tasks || []).map(function (t) {
      var line = (q.matrix || {})[t.id] || {};
      return '<div>' + esc(t.id) + ' <span class="none">' + esc(t.context || '') + '</span></div>' + letters.map(function (L) {
        var v = line[L];
        return '<div class="' + (v === true ? 'ok' : v === false ? 'bad' : 'none') + '" style="text-align:center">' + (v === true ? '✓' : v === false ? '✗' : '—') + '</div>';
      }).join('');
    }).join('');
    var ec = q.effort_check || {};
    el('quality').innerHTML = '<div class="cards">' + q.modes.map(function (m) {
      return '<article class="card"><h3>' + esc(m.letter) + ' · ' + esc(m.label) + '</h3>' +
        kv('Заданий пройдено', m.passed, 0, 'из ' + m.total) + kv('Запросов выполнено', m.requests_done, 0, 'из ' + m.requests_planned) +
        kv('Приёмка черновика', m.draft_accept_pct, 1, '%') + kv('Максимум температуры', m.core_max_c, 1, '°C') + kv('Пик потребления', m.power_max_w, 1, 'Вт') +
        kv('Энергия набора', m.energy_j, 0, 'Дж') + '</div></article>';
    }).join('') + '</div><article class="card"><h3>Матрица заданий × конфигурация</h3><div style="overflow-x:auto"><div class="qgrid" style="--n:' + letters.length +
      '"><div class="h">Задание</div>' + letters.map(function (L) { return '<div class="h" style="text-align:center">' + esc(L) + '</div>'; }).join('') + matrix +
      '</div></div><p class="note">Прогон <code>' + esc(q.run) + '</code> · ' + esc(q.started) + ' — ' + esc(q.finished) + ' · reasoning effort: ' +
      pill(ec.verdict === 'CONFIRMED' ? 'validated' : 'failed', (ec.verdict || '—') + ', ' + (ec.requests_checked === undefined ? '—' : ec.requests_checked) + ' запросов') +
      ' · ' + srcLinks(q.source, q.commit) + (q.readme ? ' · <a href="../' + esc(q.readme) + '">README</a>' : '') + '</p></article>';
  }

  function renderAggregate(d) {
    var items = (d.not_measured || []).filter(function (x) { return /суммарн|одновременн/i.test(x); });
    el('aggregate').innerHTML = d.aggregate ? '' : '<div class="empty"><b>Не измерялось.</b> ' +
      (items.length ? items.map(esc).join(' ') : 'Измерений суммарной производительности при одновременной работе нескольких конфигураций в данных нет.') + '</div>';
  }

  function renderHistory() {
    var rows = ALL.filter(matches);
    el('history-count').textContent = rows.length + ' из ' + ALL.length + ' записей';
    el('history-table').querySelector('tbody').innerHTML = rows.map(function (r) {
      var pf, dec, ttft, first;
      if (r.kind === 'cell') {
        pf = val(r.cell.metrics.prefill_tok_s.median); dec = val(r.cell.metrics.decode_tok_s.median); ttft = val(r.cell.metrics.ttft_s.median, 2);
        first = esc(r.date) + '<br><a href="../' + esc(r.source) + '" target="_blank" rel="noopener">' + esc(r.run) + '</a>';
      } else if (r.kind === 'variant') {
        pf = dcell(r.vc.prefill_tok_s); dec = dcell(r.vc.decode_tok_s); ttft = dcell(r.vc.ttft_s);
        first = esc(r.date) + '<br><a href="../' + esc(r.source) + '" target="_blank" rel="noopener">' + esc(r.run) + '</a>';
      } else {
        var m = r.legacy.metrics || {};
        pf = val(m.prefill_tokens_per_second); dec = val(m.decode_tokens_per_second); ttft = val(m.ttft_first_visible_text_s, 3);
        first = esc(r.date) + '<br>' + txt(r.run);
      }
      return '<tr><td>' + first + '</td><td>' + txt(r.model) + '</td><td>' + txt(r.quant) + '</td><td>' + txt(r.engine) + '</td><td>' + txt(r.gpu) +
        (r.letter ? ' <span class="none">(' + esc(r.letter) + ')</span>' : '') + '</td><td>' + kctx(r.window_tokens) + '</td><td class="num">' + pf +
        '</td><td class="num">' + dec + '</td><td class="num">' + ttft + '</td><td>' + pill(r.status) + '</td><td>' + files(r) + '</td></tr>';
    }).join('') || '<tr><td colspan="11" class="none">По выбранным условиям записей нет.</td></tr>';
  }

  function renderInfo(d) {
    var s = d.summary || {};
    el('lab-status').textContent = 'Baseline: валидировано ' + (s.baseline_cells || 0) + ' ячеек · качество ' + (s.quality || '—') +
      ' · вариантов сверено ' + (s.variants || 0) + ', прирост ' + (s.variants_gain || 0) +
      ((d.blockers || []).length ? ' · блокеров ' + d.blockers.length : '');
    el('updated-date').textContent = 'Данные на ' + (d.generated_on || '—') + ' ' + (d.updated_time_msk || '') + ' MSK';
    el('run-count').textContent = (s.legacy_runs || 0) + ' прежних запусков · ' + (d.sources || []).length + ' файлов-источников';
    el('hero-note').textContent = d.note || '';
    repo = d.repo || null;
    el('hardware-grid').innerHTML = (d.hardware || []).map(function (g) {
      return '<article class="hardware-card"><h3>' + esc(g.name) + '</h3><p>' + esc(g.role) + '</p><div class="hardware-meta"><span>' + val(g.vram_gib, 0, 'GiB VRAM') +
        '</span><span class="pill">' + esc(g.config ? 'конфигурация ' + g.config : '') + '</span><span class="none">слот ' + val(g.slot, 0) + ' · ' + esc(g.link_max || '') +
        ' · ' + val(g.power_limit_w, 0, 'Вт') + '</span></div><p class="note">' + esc(g.status) + '</p><p class="note">' + esc(g.details) + '</p></article>';
    }).join('') || '<div class="empty">Данных об аппаратной части нет.</div>';
    var env = d.env || {};
    var mdl = env.model || {};
    el('env-strip').innerHTML = '<article class="card"><h3>Условия измерений (контроль)</h3><div class="kv">' +
      '<div class="kv"><span>Модель</span><b>' + txt(mdl.name) + '</b></div><div class="kv"><span>Квантование</span><b>' + txt(mdl.variant) + '</b></div>' +
      '<div class="kv"><span>Черновик</span><b>' + txt(mdl.draft) + '</b></div><div class="kv"><span>Движок</span><b>' + txt(env.engine) + '</b><small>sha256 ' + esc(String(env.engine_sha256 || '').slice(0, 12)) + '</small></div>' +
      '<div class="kv"><span>Драйвер</span><b>' + txt(env.driver) + '</b></div><div class="kv"><span>Контейнер</span><b style="white-space:normal;text-align:left">' + txt(d.container) + '</b></div></div></article>';
    el('stages').innerHTML = '<table class="plain">' + (d.stages || []).map(function (x) {
      return '<tr><td>' + esc(x.id) + '</td><td><b>' + esc(x.name) + '</b><br><span class="note">' + esc(x.summary) + '</span>' + (x.open ? '<br><span class="note">Открыто: ' + esc(x.open) + '</span>' : '') +
        '</td><td>' + pill(x.status) + (x.done ? '<br><span class="note">' + esc(x.done) + '</span>' : '') + '</td><td>' + (x.link ? '<a href="../' + esc(x.link) + '">файл</a>' : '') + '</td></tr>';
    }).join('') + '</table>';
    el('blockers').innerHTML = (d.blockers || []).length ? '<ul class="tight">' + d.blockers.map(function (b) {
      return '<li><b>' + esc(b.what) + '</b> ' + pill('blocked') + '<br><span class="note">Причина: ' + esc(b.reason) + '</span><br><span class="note">Снять: ' + esc(b.remove) +
        ' (за кем: ' + esc(b.owner) + ', с ' + esc(b.since) + ')</span></li>';
    }).join('') + '</ul>' : '<p class="note">Активных блокеров нет.</p>';
    el('not-measured').innerHTML = (d.not_measured || []).length ? '<ul class="tight">' + d.not_measured.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>' : '<p class="note">Список пуст.</p>';
    el('sources').innerHTML = '<div class="src">' + (d.sources || []).map(function (x) {
      return '<div><span>' + esc(x.title) + ' <code>' + esc(x.path) + '</code></span><span style="white-space:nowrap"><a href="../' + esc(x.path) + '">файл</a> · ' +
        diff(x.commit) + '</span></div>';
    }).join('') + '</div>';
    var ck = d.checks || {};
    el('checks').innerHTML = '<article class="card"><h3>Проверки оборудования</h3>' +
      (ck.vram ? '<p class="note">VRAM: ' + ck.vram.map(function (x) { return 'слот ' + esc(x.slot) + ' — ' + esc(x.result) + ' (' + esc(x.part) + ')'; }).join(' · ') + '</p>' : '') +
      (ck.p2p ? '<p class="note">P2P для C: потолок прироста ' + val(ck.p2p.ceiling_gain_pct_max, 2, '%') + ' при пороге ' + val(ck.p2p.threshold_pct, 1, '%') + ' — ' + esc(ck.p2p.conclusion) + '</p>' : '') + '</article>';
  }

  function renderAll() {
    if (!DATA) { return; }
    renderFilters();
    renderCells();
    renderVariants();
    renderHistory();
  }

  function boot(d) {
    try {
      DATA = d;
      ALL = records(d);
      renderInfo(d);
      renderQuality(d);
      renderAggregate(d);
      renderAll();
    } catch (e) {
      el('lab-status').textContent = 'Ошибка отрисовки панели: ' + e.message;
      if (window.console) { console.error(e); }
    }
  }
  el('reset').onclick = function () { state = { f: {}, metric: 'decode', variant: null }; renderAll(); };
  if (window.GPU_LAB_DASHBOARD) {
    boot(window.GPU_LAB_DASHBOARD);
  } else {
    fetch('./data/dashboard.json').then(function (r) { if (!r.ok) { throw new Error('HTTP ' + r.status); } return r.json(); }).then(boot)
      .catch(function (e) { el('lab-status').textContent = 'Не удалось загрузить данные панели: ' + e.message; });
  }
})();
