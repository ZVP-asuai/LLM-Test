#!/usr/bin/env node
/* ct131-compare.js — сравнение ladder CT131 (qf131) с базой CT128 qf-final
 * (commit 3fe0a6b, база набора ed45338). Только совпадающие (task_id,
 * repeat_id); средние по окну. Поля: ttft_engine_s, effective_prefill_tps,
 * decode_tps, total_s, usage.total_tokens; VRAM/t°/энергия — из
 * results-ladder-KK/<eng>/telemetry.csv (если есть) и run.json.gpu_watch.
 * Запуск из benchmarks/results/2026: node <...>/ct131-compare.js */
'use strict';
const fs = require('fs');
const A = './ct131-20261207';           // CT131 (порт 8085, KV4 384K)
const B = './ct128-20261208/qengine-final'; // CT128 лаб, qf-final (1.7.4)
const ENG_A = 'qf131', ENG_B = 'qf-final';
const WINDOWS = ['8K', '32K', '64K', '128K', '256K', '384K'];

function raw(dir) {
  const p = dir + '/raw.jsonl';
  if (!fs.existsSync(p)) return null;
  return fs.readFileSync(p, 'utf8').split('\n').filter(Boolean)
    .map(l => JSON.parse(l))
    .filter(t => t.status === 'ok');
}
function mean(xs) { return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null; }
function r1(x) { return x === null ? 'N/A' : Math.round(x * 10) / 10; }
function pct(a, b) { return (a && b) ? Math.round((a / b - 1) * 1000) / 10 : null; }
function tele(dir) {
  const p = dir + '/telemetry.csv';
  if (!fs.existsSync(p)) return null;
  const rows = fs.readFileSync(p, 'utf8').split('\n').slice(1)
    .map(l => l.split(',')).filter(c => c.length >= 9);
  const num = (c, i) => { const v = parseFloat(c[i]); return isNaN(v) ? null : v; };
  const temp = rows.map(c => num(c, 2)).filter(x => x !== null);
  const mem = rows.map(c => num(c, 3)).filter(x => x !== null);
  const pow = rows.map(c => num(c, 1)).filter(x => x !== null);
  const vram = rows.map(c => num(c, 8)).filter(x => x !== null);
  return {
    max_core_c: temp.length ? Math.max(...temp) : null,
    max_mem_c: mem.length ? Math.max(...mem) : null,
    avg_power_w: mean(pow),
    energy_j: pow.length ? Math.round(pow.reduce((a, b) => a + b, 0) * 1) : null,
    max_vram_mib: vram.length ? Math.max(...vram) : null,
    samples: rows.length,
  };
}

const lines = [];
lines.push('Окно | n | TTFT c (131/128, Δ%) | prefill t/s | decode t/s | total c | токены | t°max 131/128 | VRAM max 131/128 | энергия 131/128 Дж');
for (const w of WINDOWS) {
  const ra = raw(`${A}/results-ladder-${w}/${ENG_A}`);
  const rb = raw(`${B}/results-ladder-${w}/${ENG_B}`);
  if (!ra || !rb) { lines.push(`${w}: НЕТ ДАННЫХ (${!ra ? 'CT131' : ''} ${!rb ? 'CT128' : ''})`); continue; }
  const key = t => t.task_id + '#' + t.repeat_id;
  const mapB = new Map(rb.map(t => [key(t), t]));
  const pairs = ra.filter(t => mapB.has(key(t))).map(t => [t, mapB.get(key(t))]);
  if (!pairs.length) { lines.push(`${w}: нет общих задач`); continue; }
  const m = (i) => [mean(pairs.map(p => p[0][i])), mean(pairs.map(p => p[1][i]))];
  const ttft = m('ttft_engine_s'), pre = m('effective_prefill_tps'),
        dec = m('decode_tps'), tot = m('total_s');
  const tok = [mean(pairs.map(p => (p[0].usage || {}).total_tokens || 0)),
               mean(pairs.map(p => (p[1].usage || {}).total_tokens || 0))];
  const ta = tele(`${A}/results-ladder-${w}/${ENG_A}`);
  const tb = tele(`${B}/results-ladder-${w}/${ENG_B}`);
  const fmt = (x) => `${r1(x[0])} / ${r1(x[1])} (${pct(x[0], x[1]) === null ? 'N/A' : (pct(x[0], x[1]) > 0 ? '+' : '') + pct(x[0], x[1]) + '%'})`;
  lines.push(`${w} | ${pairs.length}/${ra.length} | TTFT ${fmt(ttft)} | pre ${fmt(pre)} | dec ${fmt(dec)} | tot ${fmt(tot)} | tok ${r1(tok[0])}/${r1(tok[1])} | t° ${ta && ta.max_core_c !== null ? ta.max_core_c : 'N/A'}/${tb && tb.max_core_c !== null ? tb.max_core_c : 'N/A'} | vram ${ta && ta.max_vram_mib || 'N/A'}/${tb && tb.max_vram_mib || 'N/A'} | E ${ta && ta.energy_j || 'N/A'}/${tb && tb.energy_j || 'N/A'}`);
}
const out = lines.join('\n') + '\n';
process.stdout.write(out);
fs.writeFileSync('./ct131-20261207/ladder-compare-vs-ct128.txt',
  'CT131 (qf131, KV4 384K) vs CT128 qf-final (1.7.4, база ed45338). ' +
  'Δ% = CT131 относительно CT128 по совпадающим (task,repeat). ' +
  't°/VRAM/E — из telemetry.csv сторон (1 Гц).\n' + out);
