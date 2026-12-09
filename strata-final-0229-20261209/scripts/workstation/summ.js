// summ.js — сводка по файлам измерений inst-*.json финальной задачи (только чтение, путь передаётся аргументом).
// Печатает по каждому экземпляру: признак успешности, время готовности API, остановку, максимумы телеметрии,
// каждый запрос (категория, промпт, токены, TTFT, скорость декодирования по API) и ключевые строки запуска
// (загрузка черновика). Поля движка по каждому запросу печатаются целиком.
"use strict";
const fs = require("fs"), path = require("path");
const dir = process.argv[2];
const files = fs.readdirSync(dir).filter((f) => /^inst-.*\.json$/.test(f)).sort();
const n = (x, d) => (typeof x === "number" ? x.toFixed(d) : String(x));
for (const f of files) {
  const j = JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"));
  const m = j.max || {};
  console.log("=== " + f + " cfg=" + j.cfg + " pair=" + j.pair + " ok=" + j.ok + " n_ok=" + j.n_ok + "/" + (j.rows || []).length +
    " api_up_s=" + j.api_up_s + " stop_s=" + j.stop_s + " failed_after_stop=" + j.unit_failed_after_stop +
    " thermal_stop=" + j.thermal_stop + " interrupted=" + j.interrupted_by_operator);
  console.log("    max temp=" + n(m.temp, 2) + " vram=" + JSON.stringify(m.vram) + " power=" + JSON.stringify(m.power) +
    " rss_mib=" + n(m.rss_mib, 0) + " cg_mib=" + n(m.cg_mib, 0) + " draft_head_mib=" + j.draft_head_mib +
    " drafter_loaded=" + JSON.stringify(j.drafter_loaded) + " startup_bad=" + JSON.stringify(j.startup_bad || []));
  for (const l of j.startup_lines || []) if (/draft layer|drafter|dflash2|MTP|split/i.test(l)) console.log("    S| " + l.slice(0, 230));
  for (const r of j.rows || []) {
    console.log("    R| " + [r.cat, r.kind, "prompt=" + r.prompt_tokens, "compl=" + r.completion_tokens, "ttft=" + n(r.ttft_s, 3),
      "api_tok_s=" + n(r.decode_tok_s_api, 2), "finish=" + r.finish, "err=" + r.error].join(" "));
    console.log("       usage=" + JSON.stringify(r.usage));
    if (r.engine) console.log("       engine=" + JSON.stringify(r.engine).slice(0, 330));
  }
}
