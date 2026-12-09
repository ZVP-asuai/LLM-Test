// req.js — таблица запросов по экземплярам финальной задачи (только чтение): движковые показатели из inst-*.json
"use strict";
const fs = require("fs"), path = require("path");
const dir = process.argv[2];
const files = fs.readdirSync(dir).filter((f) => /^inst-.*\.json$/.test(f)).sort();
const only = process.argv[3] || "";
for (const f of files) {
  if (only && f.indexOf(only) < 0) continue;
  const j = JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"));
  console.log("=== " + f + " keys=" + Object.keys(j).join(","));
  for (const r of j.rows || []) {
    const e = r.engine || {};
    console.log("  " + [r.cat, r.kind, "pt=" + r.prompt_tokens, "ct=" + r.completion_tokens, "ttft=" + r.ttft_s,
      "dec_api=" + r.decode_tok_s_api, "fin=" + r.finish, "eng=" + JSON.stringify(e)].join(" | "));
  }
}
