// c6-extra.js — вспомогательные подсчёты по опубликованным данным серии.
// Запускать из каталога цикла: node scripts/c6-extra.js raw/series/extra.txt (аргумент — файл для записи результата, необязателен).
// Читает raw/series/req-<run>.jsonl, raw/series/lab-<run>.jsonl, raw/host/*.jsonl; ничего не меняет.
// 1) диапазоны по категориям; 2) разные длины ответа на один и тот же промпт; 3) карты и потоки движка во время decode;
// 4) маска clocks_throttle_reasons.active; 5) загрузка соседей на хосте за время от первой остановки прода до возврата.
"use strict";
const fs = require("fs"), path = require("path");
const S = path.join("raw", "series"), H = path.join("raw", "host");
const jl = p => fs.readFileSync(p, "utf8").split("\n").filter(s => s.trim()).map(s => JSON.parse(s));
const clean = a => a.filter(x => x !== undefined && x !== null && !Number.isNaN(x)).sort((x, y) => x - y);
const fmt = x => typeof x === "number" ? (Math.abs(x) >= 100 ? x.toFixed(1) : x.toFixed(2)).replace(/\.?0+$/, "") : String(x);
const med = a => { a = clean(a); return a.length ? a[a.length >> 1] : NaN; };
const st = a => { a = clean(a); return a.length ? "мин " + fmt(a[0]) + " медиана " + fmt(a[a.length >> 1]) + " макс " + fmt(a[a.length - 1]) + " (n=" + a.length + ")" : "n=0"; };
const rng = a => { a = clean(a); return a.length ? fmt(a[0]) + "–" + fmt(a[a.length - 1]) + " (n=" + a.length + ")" : "n=0"; };
const out = [];
const P = (s = "") => out.push(s);

const runs = fs.readdirSync(S).filter(f => /^req-.*\.jsonl$/.test(f)).sort().map(f => f.slice(4, -6));
const all = [], labOf = {};
for (const run of runs) {
  const rs = jl(path.join(S, "req-" + run + ".jsonl")).filter(r => r.t_end);
  labOf[run] = jl(path.join(S, "lab-" + run + ".jsonl")).filter(r => r.gpu && r.dt);
  for (const r of rs) all.push(r);
}
const inWin = (g, r) => r.t_first && r.t_last && g.t >= r.t_first && g.t - g.dt <= r.t_last;

P("== Вспомогательные подсчёты по серии (c6-extra.js)");
P("запросов " + all.length + ", с ошибкой " + all.filter(r => r.error).length + ", экземпляров " + runs.length);
P("");
P("== 1) Диапазоны по категориям (все экземпляры)");
P("категория     входные токены | выходные токены | prefill, мс | принято черновиков, % | decode, ток/с | попадания кэша экспертов, %");
for (const c of ["cold", "warm", "new", "short", "8k_new", "8k_reuse", "after_long", "longgen", "image", "warm_end"]) {
  const a = all.filter(r => r.cat === c);
  P(c.padEnd(13) + rng(a.map(r => r.prompt_tokens)).replace(/ \(n=.*\)/, "").padEnd(6) + " | " + rng(a.map(r => r.generated)).padEnd(12) + " | " +
    rng(a.map(r => r.prefill_ms)).padEnd(11) + " | " + rng(a.map(r => r.drafts_n ? 100 * r.drafts_ok / r.drafts_n : undefined)).padEnd(13) + " | " +
    rng(a.map(r => r.tok_s)).padEnd(13) + " | " + rng(a.map(r => r.dec_hit_pct)));
}
P("KV, % чтений блоков из видеопамяти: " + st(all.map(r => r.kv_hit_pct)) + " ; из RAM за запрос, МиБ: " + st(all.map(r => r.kv_ram_mib)));
P("самые медленные запросы: " + all.slice().sort((a, b) => a.tok_s - b.tok_s).slice(0, 3).map(r => r.run + "/" + r.cat + " " + r.tok_s).join("; "));
P("");
P("== 2) Ответы на один и тот же промпт (cold и warm; reasoning_chars — длина текста размышления, знаков)");
const cw = { BASE: [], PIN: [] };
let n = 0, diff = 0;
for (const run of runs) {
  const rs = all.filter(r => r.run === run);
  for (const r of rs.filter(r => r.cat === "cold" || r.cat === "warm")) cw[r.cfg].push(r.reasoning_chars);
  const c = rs.find(r => r.cat === "cold"), w = rs.find(r => r.cat === "warm");
  if (c && w) { n++; if (c.reasoning_chars !== w.reasoning_chars) diff++; }
}
const tot = [...cw.BASE, ...cw.PIN];
for (const c of ["BASE", "PIN"]) P(c + ": значений " + cw[c].length + ", разных " + new Set(cw[c]).size + " (" + cw[c].join(", ") + ")");
P("всего " + tot.length + ", разных " + new Set(tot).size + "; экземпляров с cold и warm: " + n + ", в них cold отличается от warm: " + diff);
const cut = all.filter(r => r.finish === "length" && r.generated === 384);
P("запросы, оборванные по лимиту 384 токенов: " + cut.length + ", из них с итоговым текстом: " + cut.filter(r => r.content_chars > 0).length +
  " ; длина размышления: " + st(cut.map(r => r.reasoning_chars)));
P("8k_new: закончилось по stop " + all.filter(r => r.cat === "8k_new" && r.finish === "stop").length + " из " + all.filter(r => r.cat === "8k_new").length +
  " ; разных длин выходов: " + new Set(all.filter(r => r.cat === "8k_new").map(r => r.generated)).size);
P("");
P("== 3) Во время decode (записи телеметрии CT128 внутри окон «первый..последний токен»)");
const by = { BASE: {}, PIN: {} };
const put = (o, k, v) => { (o[k] = o[k] || []).push(v); };
let masks = {}, labAll = 0, samples = [];
for (const run of runs) {
  const rs = all.filter(r => r.run === run), o = by[rs[0].cfg];
  for (const g of labOf[run]) {
    labAll += g.gpu.length;
    for (const x of g.gpu) masks[x[7]] = (masks[x[7]] || 0) + 1;
    if (!rs.some(r => inWin(g, r))) continue;
    for (const x of g.gpu) {
      put(o, "u" + x[0], x[1]); put(o, "pw", x[3]); put(o, "clk", x[5]); put(o, "t", x[4]);
      samples.push({ m: x[7], clk: x[5] });
    }
    if (g.th) { put(o, "run", g.th.run); put(o, "wait", g.th.wait); }
  }
}
for (const c of ["BASE", "PIN"]) {
  const o = by[c];
  P(c + ": загрузка GPU0 " + st(o.u0) + " ; GPU1 " + st(o.u1));
  P("     потоки движка run % " + st(o.run) + " ; ожидание в очереди % " + st(o.wait));
  P("     частота GPU, МГц " + st(o.clk) + " ; мощность, Вт " + st(o.pw) + " ; температура, C " + st(o.t));
}
P("");
P("== 4) Маска clocks_throttle_reasons.active");
const has = (m, b) => (m & b) !== 0;
const THERM = 0x8 | 0x20 | 0x40 | 0x80;
P("за всю серию: " + Object.keys(masks).sort((a, b) => a - b).map(k => "0x" + Number(k).toString(16) + " — " + masks[k]).join("; ") +
  " (всего " + labAll + " записей; бит теплового или аппаратного замедления 0x8, 0x20, 0x40, 0x80 — " +
  Object.keys(masks).filter(k => has(Number(k), THERM)).reduce((s, k) => s + masks[k], 0) + " записей)");
for (const b of [0x4, 0x200, 0x400]) {
  const s = samples.filter(x => has(x.m, b)), r = samples.filter(x => !has(x.m, b));
  P("в decode (" + samples.length + " записей): бит 0x" + b.toString(16) + " установлен в " + s.length +
    " (" + (100 * s.length / samples.length).toFixed(1) + " %); медианная частота с ним " + fmt(med(s.map(x => x.clk))) +
    " МГц, без него " + fmt(med(r.map(x => x.clk))) + " МГц");
}
P("");
P("== 5) Загрузка соседей на хосте (raw/host/*.jsonl) с 15:13:10 до 16:06:56 МСК (первая остановка прода — возврат)");
const msk = t => { const s = Math.floor((t + 3 * 3600) % 86400); return [s / 3600 | 0, (s / 60 | 0) % 60, s % 60]; };
const rows = ["host-1520.jsonl", "host-1533.jsonl", "host-failed-attempt.jsonl"].flatMap(f => jl(path.join(H, f))).filter(x => x.ct && x.dt);
const A = 15 * 3600 + 13 * 60 + 10, B = 16 * 3600 + 6 * 60 + 56;
const sec = x => { const h = msk(x.t); return h[0] * 3600 + h[1] * 60 + h[2]; };
const win = rows.filter(x => sec(x) >= A && sec(x) <= B);
const hh = x => msk(x).map(v => String(v).padStart(2, "0")).join(":");
P("телеметрия хоста: " + rows.length + " записей, " + hh(Math.min(...rows.map(x => x.t))) + "–" + hh(Math.max(...rows.map(x => x.t))) + " МСК; в окне " + win.length);
for (const k of ["131", "132", "136", "vm206", "vm200"]) {
  const v = win.map(x => x.ct[k] || 0);
  P("CT/VM " + k.padEnd(6) + " средняя " + (v.reduce((s, x) => s + x, 0) / v.length).toFixed(2) + " %, максимум " + fmt(Math.max(...v)) +
    " %, секунд с загрузкой >= 10 %: " + v.filter(x => x >= 10).length + " из " + v.length);
}
const txt = out.join("\n") + "\n";
if (process.argv[2]) fs.writeFileSync(process.argv[2], txt);
process.stdout.write(txt);
