// fr-analyze.mjs — анализ данных final-research-20261208 (направления №1, №2)
// Использование: node fr-analyze.mjs <dir2-probes.jsonl> <dir2c-probes.jsonl>
// Выход: markdown-таблицы для report.md
import fs from 'fs';

const [f2, f2c] = process.argv.slice(2);
const read = f => fs.existsSync(f) ? fs.readFileSync(f, 'utf8').trim().split('\n').filter(Boolean).map(l => JSON.parse(l)) : [];
const rows2 = read(f2), rows2c = read(f2c);

const fmt = (x, d = 1) => x == null ? '—' : Number(x).toFixed(d);
const med = a => { const s = [...a].sort((x, y) => x - y); const m = Math.floor(s.length / 2); return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };

console.log('## Direction #2: controlled experiment (dir2-probes.jsonl)');
console.log('');
console.log('| tag | prefill tok/s | decode tok/s | TTFT s | prompt tok |');
console.log('|---|---:|---:|---:|---:|');
for (const j of rows2) console.log(`| ${j.tag} | ${fmt(j.prefill_tok_s)} | ${fmt(j.decode_tok_s)} | ${fmt(j.ttft_s, 2)} | ${j.prompt_tokens} |`);

// baseline stats (A-3..A-5 stable)
const base = rows2.filter(j => /^A-[345]-8k$/.test(j.tag)).map(j => j.prefill_tok_s);
const baseMed = med(base);
console.log('');
console.log(`Baseline (A-3/4/5): median ${fmt(baseMed)} tok/s, values ${base.map(x => fmt(x)).join(', ')}`);
console.log('');
console.log('## c1 penalty after long context (first 8K after long, vs baseline median)');
console.log('| long ctx | seq1 c1 | Δ% | seq2 c1 | Δ% | c2 (s1) | c3 (s1) | c2 (s2) | c3 (s2) |');
console.log('|---|---:|---:|---:|---:|---:|---:|---:|---:|');
for (const size of ['64k', '128k', '192k', '255k']) {
  const g = t => rows2.find(j => j.tag === t);
  const c1a = g(`B1-${size}-c1`), c2a = g(`B1-${size}-c2`), c3a = g(`B1-${size}-c3`);
  const c1b = g(`B2-${size}-c1`), c2b = g(`B2-${size}-c2`), c3b = g(`B2-${size}-c3`);
  const d = x => x ? fmt((x.prefill_tok_s / baseMed - 1) * 100) + '%' : '—';
  console.log(`| ${size} | ${c1a ? fmt(c1a.prefill_tok_s) : '—'} | ${d(c1a)} | ${c1b ? fmt(c1b.prefill_tok_s) : '—'} | ${d(c1b)} | ${c2a ? fmt(c2a.prefill_tok_s) : '—'} | ${c3a ? fmt(c3a.prefill_tok_s) : '—'} | ${c2b ? fmt(c2b.prefill_tok_s) : '—'} | ${c3b ? fmt(c3b.prefill_tok_s) : '—'} |`);
}

if (rows2c.length) {
  console.log('');
  console.log('## Stage C + P260 (dir2c-probes.jsonl, after server restart)');
  console.log('| tag | prefill tok/s | decode tok/s | TTFT s | prompt tok |');
  console.log('|---|---:|---:|---:|---:|');
  for (const j of rows2c) console.log(`| ${j.tag} | ${fmt(j.prefill_tok_s)} | ${fmt(j.decode_tok_s)} | ${fmt(j.ttft_s, 2)} | ${j.prompt_tokens} |`);
  const cbase = rows2c.filter(j => /^C-[1-5]-8k$/.test(j.tag)).map(j => j.prefill_tok_s);
  if (cbase.length) console.log(`\nStage C baseline (C-1..5): median ${fmt(med(cbase))} tok/s vs Stage A baseline ${fmt(baseMed)} — restart recovery check.`);
}

// Direction #1: 260W cells old vs new
console.log('');
console.log('## Direction #1: 260W cells (ladder v2 existing + P260 fresh)');
const ladderF = 'data/ladder/probes.jsonl';
if (fs.existsSync('../../../../' + ladderF) || fs.existsSync(ladderF)) {
  // handled outside; placeholder
}