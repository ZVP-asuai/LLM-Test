// xcheck.js — сверка локальных копий сценариев и конфигураций с манифестом комплекта и записанными суммами CT128 (только чтение)
"use strict";
const fs = require("fs"), path = require("path"), crypto = require("crypto");
const F = "C:/Users/WIN-TEST-AI/Documents/CT128/final";
const C = F + "/ct128/final-20261209";
const sha = (p) => crypto.createHash("sha256").update(fs.readFileSync(p)).digest("hex");
// манифест комплекта: строки sha256 *./relative (внутри final-20261209/)
const man = {};
for (const l of fs.readFileSync(C + "/tests/bundle-manifest-final.txt", "utf8").split("\n")) {
  const m = /^([0-9a-f]{64})\s+\*?\.?\/?(.*)$/.exec(l.trim());
  if (m) man[m[2]] = m[1];
}
console.log("manifest entries=" + Object.keys(man).length + " first=" + Object.keys(man).slice(0, 3).join(" | "));
const comp = {};
for (const l of fs.readFileSync(C + "/tests/component-sha256.txt", "utf8").split("\n")) {
  const m = /^([0-9a-f]{64})\s+\/var\/lib\/strata-data\/(.*)$/.exec(l.trim());
  if (m) comp[m[2]] = m[1];
}
const check = (local, key, manKey) => {
  let ok = true;
  if (!fs.existsSync(local)) return console.log("MISSING local " + local);
  const h = sha(local);
  if (key && comp[key] !== undefined) { const r = comp[key] === h; ok = ok && r; if (!r) console.log("DIFF vs component-sha256: " + key + " recorded=" + comp[key].slice(0, 12) + " local=" + h.slice(0, 12)); }
  if (manKey && man[manKey] !== undefined) { const r = man[manKey] === h; ok = ok && r; if (!r) console.log("DIFF vs bundle manifest: " + manKey + " manifest=" + man[manKey].slice(0, 12) + " local=" + h.slice(0, 12)); }
  console.log((ok ? "ok   " : "FAIL ") + h.slice(0, 16) + " " + local.replace(F + "/", "") + (man[manKey] ? " [in bundle]" : "") + (comp[key] ? " [in comp]" : ""));
};
for (const f of ["config-prev.json", "config-rollback.json", "config-df2.json", "config-mtp.json", "config-mtpr.json", "config-final.json", "config-ct130.json", "strata-final.service.copy"])
  check(C + "/" + f, "final-20261209/" + f, null);
for (const f of fs.readdirSync(F + "/ct130")) check(F + "/ct130/" + f, "final-20261209/ct130/" + f, "ct130/" + f);
for (const f of fs.readdirSync(F + "/bin")) check(F + "/bin/" + f, "final-20261209/bin/" + f, "bin/" + f);
// ключевые компоненты комплекта по манифесту
for (const k of ["engine/0.1.73-linux-x86_64-cuda-cuda13/strata", "engine/0.1.73-linux-x86_64-cuda-cuda13/strata-split-2-sm86", "engine/0.1.73-linux-x86_64-cuda-cuda13/strata-vision",
  "pack/unsloth-ud-q4_k_xl-ablm06/dense.bin", "expert-profile.bin", "mtp/rt-q4_0/experts.bin", "mtp/rt-q4_0/dense.bin", "config-ct130.json", "config-final.json", "strata-final.service.copy"])
  console.log("manifest " + (man[k] || "(absent)") + "  " + k);
const tops = {};
for (const k of Object.keys(man)) { const t = k.split("/").slice(0, 2).join("/"); tops[t] = (tops[t] || 0) + 1; }
console.log("manifest by dir: " + JSON.stringify(tops));
