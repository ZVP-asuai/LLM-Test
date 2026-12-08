// build-html-report.mjs — генерация report.html (SVG-графики + таблицы) из raw/*.jsonl
// Запуск из каталога final-research-20261208: node scripts/build-html-report.mjs
import fs from 'fs';

const read = f => fs.existsSync(f) ? fs.readFileSync(f, 'utf8').trim().split('\n').filter(Boolean).map(l => JSON.parse(l)) : [];
const rows2 = read('raw/dir2-probes.jsonl');
const rows2c = read('raw/dir2c-probes.jsonl');
const fmt = (x, d = 1) => x == null ? '—' : Number(x).toFixed(d);
const med = a => { const s = [...a].sort((x, y) => x - y); const m = Math.floor(s.length / 2); return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };

const base = rows2.filter(j => /^A-[345]-8k$/.test(j.tag)).map(j => j.prefill_tok_s);
const baseMed = med(base);
const g = t => rows2.find(j => j.tag === t);

// ---- Chart 1: c1 penalty by long-context size ----
const sizes = ['64k', '128k', '192k', '255k'];
const c1 = sizes.map(s => [g(`B1-${s}-c1`), g(`B2-${s}-c1`)]);
function svgChart1() {
  const W = 720, H = 320, pad = 50;
  const maxV = 3800, minV = 1800;
  const y = v => H - pad - (v - minV) / (maxV - minV) * (H - 2 * pad);
  const bw = 46, gap = 26;
  let s = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" font-family="sans-serif" font-size="12">`;
  s += `<text x="${W / 2}" y="18" text-anchor="middle" font-size="15" font-weight="bold">Prefill 8K: первый контрольный (c1) после длинного контекста vs baseline</text>`;
  // baseline line
  s += `<line x1="${pad}" y1="${y(baseMed)}" x2="${W - pad}" y2="${y(baseMed)}" stroke="#2a7" stroke-width="2" stroke-dasharray="6 4"/>`;
  s += `<text x="${W - pad - 4}" y="${y(baseMed) - 6}" text-anchor="end" fill="#2a7">baseline медиана ${fmt(baseMed)}</text>`;
  sizes.forEach((sz, i) => {
    const x0 = pad + 30 + i * (2 * bw + gap + 30);
    [0, 1].forEach(k => {
      const j = c1[i][k];
      if (!j) return;
      const v = j.prefill_tok_s;
      const x = x0 + k * (bw + 6);
      const dp = ((v / baseMed - 1) * 100).toFixed(1);
      s += `<rect x="${x}" y="${y(v)}" width="${bw}" height="${y(minV) - y(v)}" fill="${k ? '#4a90d9' : '#e8843a'}" opacity="0.85"/>`;
      s += `<text x="${x + bw / 2}" y="${y(v) - 6}" text-anchor="middle">${fmt(v)}</text>`;
      s += `<text x="${x + bw / 2}" y="${y(v) + 16}" text-anchor="middle" fill="#fff" font-size="11">${dp}%</text>`;
    });
    s += `<text x="${x0 + bw + 3}" y="${H - pad + 18}" text-anchor="middle">после ${sz}</text>`;
    s += `<text x="${x0 + bw + 3}" y="${H - pad + 33}" text-anchor="middle" font-size="10" fill="#666">seq1 | seq2</text>`;
  });
  s += `<line x1="${pad}" y1="${y(minV)}" x2="${W - pad}" y2="${y(minV)}" stroke="#333"/>`;
  s += `<text x="14" y="${y(maxV) + 4}">4000</text><text x="14" y="${y(minV) + 4}">1800</text>`;
  s += `</svg>`;
  return s;
}

// ---- Chart 2: slow-start vs archive size ----
const pts = [
  { x: 66.5, y: 349, l: '64K→349 мс (seq1)' }, { x: 66.5, y: 387, l: '64K→387 мс (seq2)' },
  { x: 132, y: 690, l: '128K→690' }, { x: 197.5, y: 976, l: '192K→976' },
  { x: 262, y: 1243, l: '255K→1243 (чистый архив)' },
  { x: 262, y: 1646, l: 'soak цикл1: 1646' }, { x: 262, y: 1725, l: 'soak цикл2: 1725' },
  { x: 262, y: 1802, l: 'soak цикл5: 1802 (грязный архив)' },
];
function svgChart2() {
  const W = 720, H = 320, pad = 55;
  const maxX = 280, maxY = 1900;
  const X = v => pad + v / maxX * (W - 2 * pad);
  const Y = v => H - pad - v / maxY * (H - 2 * pad);
  let s = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" font-family="sans-serif" font-size="12">`;
  s += `<text x="${W / 2}" y="18" text-anchor="middle" font-size="15" font-weight="bold">Slow-start «slot + copy» ∝ размеру архивируемого разговора (мс)</text>`;
  // linear fit ~4.6 us/token from (66.5,349)-(262,1243)
  const x1 = 66.5, y1 = 349, x2 = 262, y2 = 1243;
  const k = (y2 - y1) / (x2 - x1);
  s += `<line x1="${X(0)}" y1="${Y(k * (0 - x1) + y1)}" x2="${X(280)}" y2="${Y(k * (280 - x1) + y1)}" stroke="#999" stroke-dasharray="5 4"/>`;
  s += `<text x="${X(150)}" y="${Y(k * (150 - x1) + y1) - 8}" fill="#666" font-size="11">≈4.6 мкс/токен (линейная аппроксимация чистого архива)</text>`;
  for (const p of pts) {
    const dirty = p.l.includes('soak');
    s += `<circle cx="${X(p.x)}" cy="${Y(p.y)}" r="6" fill="${dirty ? '#c0392b' : '#2a7'}"/>`;
    s += `<text x="${X(p.x) + 9}" y="${Y(p.y) + 4}" font-size="11" fill="${dirty ? '#c0392b' : '#333'}">${p.l}</text>`;
  }
  s += `<line x1="${pad}" y1="${Y(0)}" x2="${W - pad}" y2="${Y(0)}" stroke="#333"/>`;
  s += `<line x1="${pad}" y1="${Y(0)}" x2="${pad}" y2="${pad}" stroke="#333"/>`;
  s += `<text x="${W - pad}" y="${H - pad + 18}" text-anchor="end">размер архивируемого разговора, тыс. токенов</text>`;
  s += `</svg>`;
  return s;
}

// ---- Chart 3: energy J/comp-tok by PL ----
const energy = [
  [280, 36.51], [270, 36.18], [260, 35.18], [250, 34.86], [240, 34.15],
  [230, 33.06], [220, 32.00], [210, 31.02], [200, 30.28],
];
function svgChart3() {
  const W = 720, H = 300, pad = 50;
  const minX = 195, maxX = 285, minY = 29, maxY = 37.5;
  const X = v => pad + (v - minX) / (maxX - minX) * (W - 2 * pad);
  const Y = v => H - pad - (v - minY) / (maxY - minY) * (H - 2 * pad);
  let s = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" font-family="sans-serif" font-size="12">`;
  s += `<text x="${W / 2}" y="18" text-anchor="middle" font-size="15" font-weight="bold">Энергоэффективность: Дж на сгенерированный токен (исправленная методика)</text>`;
  s += `<polyline points="${energy.map(([p, j]) => `${X(p)},${Y(j)}`).join(' ')}" fill="none" stroke="#4a90d9" stroke-width="2.5"/>`;
  for (const [p, j] of energy) {
    s += `<circle cx="${X(p)}" cy="${Y(j)}" r="4.5" fill="${p === 260 ? '#e8843a' : '#4a90d9'}"/>`;
    s += `<text x="${X(p)}" y="${Y(j) - 9}" text-anchor="middle" font-size="11">${j.toFixed(2)}</text>`;
    s += `<text x="${X(p)}" y="${H - pad + 16}" text-anchor="middle" font-size="11">${p}Вт</text>`;
  }
  s += `<text x="${X(260)}" y="${Y(35.18) + 22}" text-anchor="middle" fill="#e8843a" font-size="11" font-weight="bold">выбор: 260 Вт</text>`;
  s += `<line x1="${pad}" y1="${Y(minY)}" x2="${W - pad}" y2="${Y(minY)}" stroke="#333"/>`;
  s += `</svg>`;
  return s;
}

// ---- tables ----
function table2() {
  let s = '<table border="1" cellpadding="4" style="border-collapse:collapse"><tr><th>tag</th><th>prefill tok/s</th><th>decode tok/s</th><th>TTFT s</th><th>prompt tok</th></tr>';
  for (const j of rows2) s += `<tr><td>${j.tag}</td><td>${fmt(j.prefill_tok_s)}</td><td>${fmt(j.decode_tok_s)}</td><td>${fmt(j.ttft_s, 2)}</td><td>${j.prompt_tokens}</td></tr>`;
  return s + '</table>';
}
function table2c() {
  if (!rows2c.length) return '<p><em>dir2c данные ещё не загружены</em></p>';
  let s = '<table border="1" cellpadding="4" style="border-collapse:collapse"><tr><th>tag</th><th>prefill tok/s</th><th>decode tok/s</th><th>TTFT s</th><th>prompt tok</th></tr>';
  for (const j of rows2c) s += `<tr><td>${j.tag}</td><td>${fmt(j.prefill_tok_s)}</td><td>${fmt(j.decode_tok_s)}</td><td>${fmt(j.ttft_s, 2)}</td><td>${j.prompt_tokens}</td></tr>`;
  return s + '</table>';
}

const html = `<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>FINAL PERFORMANCE RESEARCH — Qwen3.8-Flash-Next / QEngine (CT128, 08.12.2026)</title>
<style>body{font-family:sans-serif;margin:24px;max-width:980px}table{font-size:12px}h1{font-size:22px}h2{font-size:18px;margin-top:28px}.note{background:#ffe;border:1px solid #cc0;padding:8px;font-size:13px}</style></head><body>
<h1>FINAL PERFORMANCE RESEARCH — Qwen3.8-Flash-Next / QEngine (CT128)</h1>
<p>08.12.2026. Стенд: 2 × RTX 3080 20 ГБ (tp), QEngine-pr56 (1.7.4+PR#56), PL 260 Вт, ctx 262144, KV8/vram, MAX_SEQS=1, NGRAM=q6. Полный текст: <a href="report.md">report.md</a>.</p>
<div class="note">Итог первого прохода: (1) деградация Prefill реальна — причина найдена (запись KV-архива при старте разговора + expert-cache churn), восстановление ко 2-му контрольному; (2) Expert Cache — рычагов с документированным эффектом не найдено; (3) PL: предварительный выбор 260 Вт, исправленная энергометрика, команда HOST для 270 Вт подготовлена владельцу. Изменения вычислений не вносились — QC-батарея не требовалась.</div>
<h2>Направление №2 — графики</h2>
${svgChart1()}
${svgChart2()}
<h2>Направление №1 — энергометрика (исправленная)</h2>
${svgChart3()}
<p>Формулы: J/tok = energy(Дж)/tokens; tok/J = tokens/energy(Дж). Energy = (avgP1+avgP2)×dur по telemetry2.csv (2 с, обе карты). Старый «tok/J 6.49» — ошибка previous-phase отчёта (обратно пропорционален J/tok × 224.6).</p>
<h2>Данные: dir2 (этапы A/B)</h2>
${table2()}
<h2>Данные: dir2c (этап C + P260)</h2>
${table2c()}
<hr><p style="font-size:11px;color:#666">Сгенерировано scripts/build-html-report.mjs, 08.12.2026. Ветка qwen38-qengine-3080x2-20261207.</p>
</body></html>`;
fs.writeFileSync('report.html', html);
console.log('report.html written:', html.length, 'bytes; rows2=', rows2.length, 'rows2c=', rows2c.length);