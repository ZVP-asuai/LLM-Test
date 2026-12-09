// soak.js — разбор журнала 15-минутной прогонки (только чтение): порядок категорий, completion/finish, тренд RSS и VRAM
"use strict";
const fs = require("fs");
const rows = fs.readFileSync(process.argv[2], "utf8").split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l));
console.log("rows=" + rows.length + " keys=" + Object.keys(rows[0]).join(","));
const cnt = {};
for (const r of rows) {
  const k = [r.cat, r.finish, r.completion_tokens].join("|");
  cnt[k] = (cnt[k] || 0) + 1;
}
console.log("cat|finish|completion -> n");
for (const k of Object.keys(cnt).sort()) console.log("  " + k + " -> " + cnt[k]);
console.log("first 9 rows:");
for (const r of rows.slice(0, 9)) console.log("  " + JSON.stringify(r).slice(0, 330));
console.log("trend (every 10th row + last):");
rows.forEach((r, i) => {
  if (i % 10 === 0 || i === rows.length - 1) {
    console.log("  #" + (i + 1) + " " + [r.t, r.ts, r.cat, "dec=" + r.decode_tok_s_api, "ttft=" + r.ttft_s, "rss=" + r.rss_mib, "cg=" + r.cg_mib,
      "vram=" + JSON.stringify(r.vram_mib || r.vram), "temp=" + JSON.stringify(r.temp || r.temp_c), "pwr=" + JSON.stringify(r.power || r.power_w)].join(" "));
  }
});
