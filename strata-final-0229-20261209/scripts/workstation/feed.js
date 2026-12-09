// feed.js — разбор сохранённого официального канала компонентов Strata (только чтение JSON, путь передаётся аргументом).
// Печатает все записи канала: компонент, версия, платформа, build_id, минимальная среда, url — чтобы подтвердить,
// какая версия движка является актуальной для Linux/CUDA.
"use strict";
const fs = require("fs");
const feed = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = [];
function walk(node, path) {
  if (Array.isArray(node)) { node.forEach((v, i) => walk(v, path + "[" + i + "]")); return; }
  if (node && typeof node === "object") {
    if (typeof node.url === "string" && /releases\/download\//.test(node.url)) {
      const keys = Object.keys(node).filter((k) => !["url", "signature", "notes"].includes(k));
      const flat = keys.map((k) => k + "=" + (typeof node[k] === "object" ? JSON.stringify(node[k]) : node[k])).join(" ");
      out.push(flat + " | " + node.url.split("/releases/download/")[1]);
    }
    for (const k of Object.keys(node)) walk(node[k], path + "." + k);
  }
}
walk(feed, "feed");
out.sort();
console.log("entries with download url: " + out.length);
console.log(out.join("\n"));
