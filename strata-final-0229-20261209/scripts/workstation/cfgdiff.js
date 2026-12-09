// cfgdiff.js — различия двух конфигураций Strata (только чтение): аргументы движка по одному, прочие ключи целиком
"use strict";
const fs = require("fs");
const load = (p) => JSON.parse(fs.readFileSync(p, "utf8"));
const [a, b] = [process.argv[2], process.argv[3]].map(load);
const S = (x) => (typeof x === "string" ? x : JSON.stringify(x));
console.log("A=" + process.argv[2] + "\nB=" + process.argv[3]);
for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) {
  if (k === "args" || k === "env") continue;
  const x = JSON.stringify(a[k]), y = JSON.stringify(b[k]);
  if (x !== y) console.log("key " + k + ":\n   A=" + x + "\n   B=" + y);
}
const ea = a.env || {}, eb = b.env || {};
for (const k of new Set([...Object.keys(ea), ...Object.keys(eb)])) if (JSON.stringify(ea[k]) !== JSON.stringify(eb[k])) console.log("env " + k + ": A=" + JSON.stringify(ea[k]) + " B=" + JSON.stringify(eb[k]));
// аргументы сгруппированы: флаг + значения до следующего флага
const groups = (arr) => {
  const g = [], pos = {};
  let cur = ["(positional)"];
  g.push(cur);
  (arr || []).forEach((x) => {
    if (typeof x === "string" && x.startsWith("--")) { cur = [x]; g.push(cur); } else cur.push(x);
  });
  g.forEach((gr, i) => { (pos[gr[0]] = pos[gr[0]] || []).push(i); });
  return { g, pos };
};
const A = groups(a.args), B = groups(b.args);
const va = (G, i) => G.g[i].slice(1).map(S).join(" ");
A.g.forEach((gr, i) => {
  const key = gr[0], ys = (B.pos[key] || []).map((j) => va(B, j)), x = va(A, i);
  if (!ys.includes(x)) console.log("arg " + key + ": A=[" + x + "]  B=" + (ys.length ? ys.map((y) => "[" + y + "]").join(" ") : "(нет)"));
});
B.g.forEach((gr, j) => {
  const key = gr[0];
  if (!(A.pos[key] || []).length) console.log("arg " + key + ": B=[" + va(B, j) + "]  (в A нет)");
});
const same = A.g.filter((gr, i) => (B.pos[gr[0]] || []).map((j) => va(B, j)).includes(va(A, i)));
console.log("n_args A=" + a.args.length + " B=" + b.args.length + " identical_groups=" + same.length + "/" + A.g.length);
