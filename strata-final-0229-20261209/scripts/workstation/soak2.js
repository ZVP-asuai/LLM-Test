// soak2.js — тренды памяти и температуры за 15-минутную прогонку (только чтение): по 5-минутным интервалам
"use strict";
const fs = require("fs");
const rows = fs.readFileSync(process.argv[2], "utf8").split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l));
const stat = (a) => {
  const s = a.slice().sort((x, y) => x - y);
  return "min=" + s[0].toFixed(0) + " med=" + s[Math.floor(s.length / 2)].toFixed(0) + " max=" + s[s.length - 1].toFixed(0);
};
for (const lo of [0, 1, 3, 5, 7, 9, 11, 13, 14.5]) {
  const hi = lo === 14.5 ? 99 : lo + 2;
  const sel = rows.filter((r) => r.t_start_min >= lo && r.t_start_min < hi);
  if (!sel.length) continue;
  console.log("min " + lo + ".." + (hi === 99 ? "end" : hi) + " n=" + sel.length +
    " | rss_mib " + stat(sel.map((r) => r.rss_mib_before)) + " | cg_mib " + stat(sel.map((r) => r.cg_mib_before)) +
    " | vram0 " + stat(sel.map((r) => r.vram_before[0])) + " vram1 " + stat(sel.map((r) => r.vram_before[1])) +
    " | temp " + stat(sel.flatMap((r) => r.temp_before)) + "/" + stat(sel.flatMap((r) => r.temp_after)) +
    " | power " + stat(sel.flatMap((r) => r.power_before)));
}
const first = rows[0], last = rows[rows.length - 1];
console.log("first rss=" + first.rss_mib_before.toFixed(0) + " cg=" + first.cg_mib_before.toFixed(0) + " t=" + first.t_start_min +
  " | last rss=" + last.rss_mib_before.toFixed(0) + " cg=" + last.cg_mib_before.toFixed(0) + " t=" + last.t_start_min);
// разница между первым и вторым запросом каждой категории и последним
for (const c of ["short", "longgen", "8k_new"]) {
  const sel = rows.filter((r) => r.cat === c);
  const d = sel.map((r) => r.decode_tok_s_api), t = sel.map((r) => r.ttft_s);
  console.log(c + " n=" + sel.length + " decode " + stat(d) + " first5=" + d.slice(0, 5).map((x) => x.toFixed(1)).join(",") +
    " last5=" + d.slice(-5).map((x) => x.toFixed(1)).join(",") + " | ttft " + stat(t));
}
const errs = rows.filter((r) => r.error);
console.log("errors=" + errs.length + " same_pids_all=" + rows.every((r) => r.same_pids) + " health_before_all_200=" + rows.every((r) => r.health_before === 200));
