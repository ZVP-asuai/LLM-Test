// medians.js — медианы скорости длинных генераций по вариантам на двух основаниях (только чтение):
// API (по времени прихода кусочков потока) и журнал движка (строки "prompt N tokens = ...").
"use strict";
const fs = require("fs"), path = require("path");
const T = "C:/Users/WIN-TEST-AI/Documents/CT128/final/ct128/final-20261209/tests";
const med = (a) => { const s = a.slice().sort((x, y) => x - y), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };
const inst = fs.readdirSync(T).filter((f) => /^inst-.*\.json$/.test(f)).map((f) => JSON.parse(fs.readFileSync(path.join(T, f), "utf8")));
const by = {};
for (const i of inst) {
  const run = i.run, cfg = i.cfg;
  const log = fs.readFileSync(path.join(T, "engine-" + run + ".log"), "latin1");
  // блоки движка в порядке запросов
  const re = /prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok\/s\), (\d+) generated in (\d+) ms \(([\d.]+) tok\/s\), drafts accepted (\d+) of (\d+)/g;
  const eng = [...log.matchAll(re)].map((m) => ({ pt: +m[1], read_ms: +m[4], prefill: +m[5], gen: +m[6], gen_ms: +m[7], tok_s: +m[8], acc: +m[9], acc_n: +m[10] }));
  (by[cfg] = by[cfg] || []).push({ run, ok: i.ok, rows: i.rows, eng });
}
for (const cfg of Object.keys(by).sort()) {
  const api = [], en = [], perCat = {};
  for (const x of by[cfg]) {
    if (!x.ok) continue;
    x.rows.forEach((r, k) => {
      if (["long1", "long2", "long3"].includes(r.cat)) {
        api.push(r.decode_tok_s_api);
        const e = x.eng[k + 1]; // k=0 — холодный запрос
        if (e && e.gen === r.completion_tokens) { en.push(e.tok_s); (perCat[r.cat] = perCat[r.cat] || { api: [], en: [] }); perCat[r.cat].api.push(r.decode_tok_s_api); perCat[r.cat].en.push(e.tok_s); }
        else console.log("  (engine row not matched: " + x.run + " " + r.cat + ")");
      }
    });
  }
  console.log(cfg + " n=" + api.length + " median API=" + med(api).toFixed(2) + " median engine=" + (en.length ? med(en).toFixed(2) : "n/a") +
    " min API=" + Math.min(...api).toFixed(2) + " max API=" + Math.max(...api).toFixed(2) + " | per cat API/engine: " +
    Object.keys(perCat).map((c) => c + "=" + med(perCat[c].api).toFixed(1) + "/" + med(perCat[c].en).toFixed(1)).join(" "));
}
// 8K: prefill по журналу движка и TTFT по API
console.log("--- 8k");
for (const x of inst) {
  const r8 = (x.rows || []).find((r) => r.cat === "8k_new");
  const log = fs.readFileSync(path.join(T, "engine-" + x.run + ".log"), "latin1");
  const m = [...log.matchAll(/prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok\/s\), (\d+) generated in (\d+) ms \(([\d.]+) tok\/s\), drafts accepted (\d+) of (\d+)/g)];
  const e8 = m.find((z) => +z[1] > 8000), c = m[0];
  if (!r8 || !r8.prompt_tokens) continue;
  console.log(x.run + " prompt=" + r8.prompt_tokens + " ttft_api=" + r8.ttft_s + " read_ms=" + (e8 && e8[4]) + " prefill_tok_s=" + (e8 && e8[5]) +
    " | cold: ttft_api=" + r8.ttft_s + " first-block read_ms=" + (c && c[4]) + " | TTFT long: " + ["long1", "long2", "long3"].map((k) => x.rows.find((r) => r.cat === k).ttft_s).join("/") +
    " quality ttft: " + x.rows.filter((r) => r.cat === "quality").map((r) => r.ttft_s).join("/"));
}
