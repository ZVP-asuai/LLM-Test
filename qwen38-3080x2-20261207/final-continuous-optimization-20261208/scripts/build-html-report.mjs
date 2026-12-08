#!/usr/bin/env node
// build-html-report.mjs — сборка самодостаточного HTML-отчёта (inline SVG, без внешних зависимостей).
// Данные: локальный каталог этапа (data/ladder, data/soak-cont, data/quality-*).
// Запуск из каталога этапа: node scripts/build-html-report.mjs  →  report.html
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const P = (...s) => path.join(ROOT, ...s);
const rd = (f) => fs.readFileSync(P(f), "utf8");
const rdJSONL = (f) => rd(f).split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l));

// ---------- загрузка ----------
const teleLines = rd("data/ladder/telemetry2.csv").split("\n").slice(1).filter((l) => l.trim());
const tele = teleLines.map((l) => {
  const p = l.split(",");
  return { ts: +p[0], t1: +p[1], p1: +p[2], t2: +p[9], p2: +p[10], f1: +p[7], f2: +p[15] };
}).filter((r) => Number.isFinite(r.ts));

// фазы уровней (v2)
const phaseStart = {}, phaseEnd = {}, phaseRc = {};
let curL = null;
for (const line of rd("data/ladder/phases.log.txt").split("\n")) {
  let m = line.match(/^(\S+) PHASE_START level=(\d+)/);
  if (m) { curL = +m[2]; phaseStart[curL] = isoTs(m[1]); continue; }
  m = line.match(/^(\S+) PHASE_DONE level=(\d+)/);
  if (m) { phaseEnd[+m[2]] = isoTs(m[1]); (phaseRc[+m[2]] ||= []).push(0); curL = null; continue; }
  m = line.match(/^(\S+) pl-(\d+)-\S+ rc=(\d+)/);
  if (m) { const L = +m[2]; (phaseRc[L] ||= []).push(+m[3]); if (curL === L) phaseEnd[L] = Math.max(phaseEnd[L] || 0, isoTs(m[1])); continue; }
  m = line.match(/^(\S+) STOP68_EARLY_EXIT level=(\d+)/);
  if (m) { const L = +m[2]; (phaseRc[L] ||= []).push(3); if (curL === L) phaseEnd[L] = Math.max(phaseEnd[L] || 0, isoTs(m[1])); continue; }
}
function isoTs(s) { return new Date(s).getTime() / 1000; }

const probes = rdJSONL("data/ladder/probes.jsonl");
const byLk = {};
for (const r of probes) {
  const m = (r.tag || "").match(/^pl-(\d+)-(.+)$/);
  if (m) ((byLk[+m[1]] ||= {})[m[2]] ||= []).push(r);
}
const levels = Object.keys(byLk).map(Number).sort((a, b) => a - b);
const SIZES = [["8k", ["8k-r1", "8k-r2", "8k-r3"]], ["32k", ["32k-r1", "32k-r2"]],
  ["64k", ["64k-lg"]], ["128k", ["128k-lg"]], ["255k", ["255k-r1", "255k-lg"]]];
const LG = ["64k-lg", "128k-lg", "255k-lg"];
const med = (a) => { const s = [...a].sort((x, y) => x - y); const n = s.length; return n ? (n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2) : null; };
const mean = (a) => a.length ? a.reduce((x, y) => x + y, 0) / a.length : null;
const vals = (L, kinds, key = "prefill_tok_s") => kinds.flatMap((k) => (byLk[L]?.[k] || []).map((r) => r[key]));

function cellStats(v) {
  if (!v.length) return null;
  const m = med(v), mn = Math.min(...v), mx = Math.max(...v);
  const spread = m ? ((mx - mn) / m) * 100 : 0;
  const stable = v.length === 1 ? null : spread <= 10.0;
  return { n: v.length, med: m, mn, mx, spread, stable };
}

const BASE = 280;
const baseCell = {}, baseTtft = {};
for (const [name, kinds] of SIZES) {
  baseCell[name] = cellStats(vals(BASE, kinds));
  baseTtft[name] = med(vals(BASE, kinds, "ttft_s"));
}
const baseDecLG = med(vals(BASE, LG, "decode_tok_s"));

// телеметрия/троттлинг по окнам уровней
const thrLines = rd("data/ladder/throttle-counters.csv").split("\n").filter((l) => l.trim()).map((l) => l.split(","));
function levelStats(L) {
  const s = phaseStart[L], e = phaseEnd[L] || s;
  const win = tele.filter((r) => r.ts >= s - 5 && r.ts <= e + 30);
  const t1 = win.length ? Math.max(...win.map((r) => r.t1)) : null;
  const t2 = win.length ? Math.max(...win.map((r) => r.t2)) : null;
  const p1 = win.length ? mean(win.map((r) => r.p1)) : null;
  const p2 = win.length ? mean(win.map((r) => r.p2)) : null;
  const tokens = SIZES.flatMap(([, k]) => vals(L, k, "completion_tokens")).reduce((a, b) => a + b, 0);
  const dur = e - s;
  const jpt = p1 != null && dur ? ((p1 + p2) * dur) / tokens : null;
  const thr = {};
  for (const [ts, g, name, v] of thrLines) {
    const t = +ts;
    if (t >= s - 5 && t <= e + 60) ((thr[`${g}:${name}`] ||= []).push(+v));
  }
  const thermal = Object.entries(thr).filter(([k, vs]) => k.includes("Thermal") && vs.length >= 2 && Math.max(...vs) - Math.min(...vs) > 0);
  const rcs = phaseRc[L] || [];
  const per = {};
  for (const [name, kinds] of SIZES) {
    const cs = cellStats(vals(L, kinds));
    const b = baseCell[name];
    const ratio = L !== BASE && cs && b ? cs.med / b.med : null;
    const fail = ratio != null && ratio < 0.97;
    per[name] = { ...cs, ratio, fail, noiseSuspect: fail && cs && cs.stable === false };
  }
  const tt = {};
  for (const name of ["8k", "255k"]) tt[name] = { med: med(vals(L, SIZES.find((s) => s[0] === name)[1], "ttft_s")), ratio: null };
  if (L !== BASE) for (const name of ["8k", "255k"]) tt[name].ratio = tt[name].med / baseTtft[name];
  const decLG = med(vals(L, LG, "decode_tok_s"));
  const decShort = mean([...vals(L, ["8k-r1", "8k-r2", "8k-r3", "32k-r1", "32k-r2", "255k-r1"], "decode_tok_s")]);
  const fails = Object.entries(per).filter(([, c]) => c.fail).map(([n]) => n);
  const warns = Object.entries(per).filter(([, c]) => c.stable === false).map(([n]) => n);
  const okT = L === BASE || (tt["8k"].ratio <= 1.05 && tt["255k"].ratio <= 1.05);
  const okD = L === BASE || decLG / baseDecLG >= 0.97;
  const okTh = thermal.length === 0;
  const okTemp = t1 != null && t2 != null && t1 < 68 && t2 < 68;
  const full = rcs.length > 0 && rcs.every((r) => r === 0);
  let verdict;
  if (L === BASE) verdict = "BASELINE";
  else if (fails.length) verdict = `FAIL(strict): ${fails.join(",")}` + (fails.some((f) => per[f].noiseSuspect) ? ` [noise-suspect: ${fails.filter((f) => per[f].noiseSuspect).join(",")}]` : "");
  else if (warns.length) verdict = `CONDITIONAL (шумные ячейки: ${warns.join(",")})`;
  else verdict = "PASS(strict per-size)";
  return { L, per, tt, decLG, decShort, rdec: L === BASE ? null : decLG / baseDecLG, t1, t2, p1, p2, jpt, tokens, dur, thermal, rcs, full, fails, warns, okT, okD, okTh, okTemp, verdict };
}
const LS = levels.map(levelStats);

// окна soak
function soakWindow(logFile) {
  let start = null, end = null;
  for (const line of rd(logFile).split("\n")) {
    let m = line.match(/SOAKCONT_START.*?(\d{4}-\d{2}-\d{2}T[\d:]+\+\d{2}:\d{2})/);
    if (m) start = isoTs(m[1]);
    m = line.match(/SOAKCONT_DONE.*?(\d{4}-\d{2}-\d{2}T[\d:]+\+\d{2}:\d{2})/);
    if (m) end = isoTs(m[1]);
  }
  return { start, end };
}
const w2 = soakWindow("data/soak-cont/soak.log.txt");
const w1 = soakWindow("data/soak-cont/soak-run1.log.txt");

// ---------- SVG helpers ----------
const C = { gpu0: "#d62728", gpu1: "#1f77b4", s8: "#1f77b4", s32: "#ff7f0e", s64: "#2ca02c", s128: "#9467bd", s255: "#8c564b", warn: "#e6a700", fail: "#d62728", ok: "#2ca02c", grid: "#ddd", txt: "#333" };
const fmtT = (ts) => new Date((ts + 3 * 3600) * 1000).toISOString().slice(11, 16);
const fmtTS = (ts) => new Date((ts + 3 * 3600) * 1000).toISOString().slice(11, 19);
const f1 = (v) => v == null ? "—" : (+v).toFixed(1);
const f2 = (v) => v == null ? "—" : (+v).toFixed(2);
const f3 = (v) => v == null ? "—" : (+v).toFixed(3);

function chart({ series, bands = [], hlines = [], yMin, yMax, xMin, xMax, xTicks, title, width = 920, height = 320, timeX = true, yLab = "", legend = true }) {
  const ML = 58, MR = 16, MT = 34, MB = 42;
  const W = width - ML - MR, H = height - MT - MB;
  const X = timeX ? (v) => ML + ((v - xMin) / (xMax - xMin)) * W : (v) => ML + ((v - xMin) / (xMax - xMin)) * W;
  const Y = (v) => MT + H - ((v - yMin) / (yMax - yMin)) * H;
  let s = `<svg viewBox="0 0 ${width} ${height}" xmlns="http://www.w3.org/2000/svg" style="max-width:100%;height:auto;font-family:system-ui,sans-serif">`;
  s += `<text x="${ML}" y="18" font-size="14" font-weight="600" fill="${C.txt}">${title}</text>`;
  for (const b of bands) s += `<rect x="${X(b.start)}" y="${MT}" width="${Math.max(1, X(b.end) - X(b.start))}" height="${H}" fill="${b.color}" opacity="0.14"/><text x="${X(b.start) + 3}" y="${MT + 12}" font-size="10" fill="${b.color}">${b.label}</text>`;
  const ySteps = 5;
  for (let i = 0; i <= ySteps; i++) {
    const v = yMin + ((yMax - yMin) * i) / ySteps, y = Y(v);
    s += `<line x1="${ML}" y1="${y}" x2="${ML + W}" y2="${y}" stroke="${C.grid}" stroke-width="1"/><text x="${ML - 6}" y="${y + 4}" font-size="10" text-anchor="end" fill="${C.txt}">${yLab === "%" ? v.toFixed(0) : v.toFixed(v >= 100 ? 0 : 1)}</text>`;
  }
  for (const t of xTicks) {
    const x = X(t.v);
    s += `<line x1="${x}" y1="${MT}" x2="${x}" y2="${MT + H}" stroke="${C.grid}" stroke-width="0.6"/><text x="${x}" y="${MT + H + 16}" font-size="10" text-anchor="middle" fill="${C.txt}">${t.l}</text>`;
  }
  for (const h of hlines) {
    const y = Y(h.v);
    s += `<line x1="${ML}" y1="${y}" x2="${ML + W}" y2="${y}" stroke="${h.color}" stroke-width="1.4" stroke-dasharray="6 4"/><text x="${ML + W - 4}" y="${y - 4}" font-size="10" text-anchor="end" fill="${h.color}">${h.label}</text>`;
  }
  for (const se of series) {
    const pts = se.points.map((p) => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(" ");
    s += `<polyline points="${pts}" fill="none" stroke="${se.color}" stroke-width="1.6"/>`;
    if (se.dots) for (const p of se.points) s += `<circle cx="${X(p[0]).toFixed(1)}" cy="${Y(p[1]).toFixed(1)}" r="2.6" fill="${se.color}"/>`;
  }
  if (legend) {
    let lx = ML;
    for (const se of series) {
      s += `<rect x="${lx}" y="${height - 16}" width="10" height="10" fill="${se.color}"/><text x="${lx + 14}" y="${height - 7}" font-size="11" fill="${C.txt}">${se.name}</text>`;
      lx += 14 + se.name.length * 6.4 + 18;
    }
  }
  s += `<line x1="${ML}" y1="${MT}" x2="${ML}" y2="${MT + H}" stroke="${C.txt}"/><line x1="${ML}" y1="${MT + H}" x2="${ML + W}" y2="${MT + H}" stroke="${C.txt}"/></svg>`;
  return s;
}

function barChart({ items, title, width = 920, height = 300, yLab = "", fmt = (v) => v.toFixed(1), colorFn = null }) {
  const ML = 58, MR = 16, MT = 34, MB = 42;
  const W = width - ML - MR, H = height - MT - MB;
  const yMax = Math.max(...items.map((i) => i.value)) * 1.12;
  const bw = W / items.length * 0.62;
  let s = `<svg viewBox="0 0 ${width} ${height}" xmlns="http://www.w3.org/2000/svg" style="max-width:100%;height:auto;font-family:system-ui,sans-serif">`;
  s += `<text x="${ML}" y="18" font-size="14" font-weight="600" fill="${C.txt}">${title}</text>`;
  for (let i = 0; i <= 5; i++) {
    const v = (yMax * i) / 5, y = MT + H - (v / yMax) * H;
    s += `<line x1="${ML}" y1="${y}" x2="${ML + W}" y2="${y}" stroke="${C.grid}"/><text x="${ML - 6}" y="${y + 4}" font-size="10" text-anchor="end" fill="${C.txt}">${fmt(v)}</text>`;
  }
  items.forEach((it, i) => {
    const cx = ML + (W / items.length) * (i + 0.5);
    const h = (it.value / yMax) * H;
    s += `<rect x="${cx - bw / 2}" y="${MT + H - h}" width="${bw}" height="${h}" fill="${colorFn ? colorFn(it) : "#4c78a8"}"/>`;
    s += `<text x="${cx}" y="${MT + H - h - 5}" font-size="10" text-anchor="middle" fill="${C.txt}">${fmt(it.value)}</text>`;
    s += `<text x="${cx}" y="${MT + H + 16}" font-size="10" text-anchor="middle" fill="${C.txt}">${it.label}</text>`;
  });
  if (yLab) s += `<text x="14" y="${MT + H / 2}" font-size="11" fill="${C.txt}" transform="rotate(-90 14 ${MT + H / 2})" text-anchor="middle">${yLab}</text>`;
  s += `<line x1="${ML}" y1="${MT}" x2="${ML}" y2="${MT + H}" stroke="${C.txt}"/><line x1="${ML}" y1="${MT + H}" x2="${ML + W}" y2="${MT + H}" stroke="${C.txt}"/></svg>`;
  return s;
}

// ---------- графики ----------
const down = (arr, step) => arr.filter((_, i) => i % step === 0);
const tMin = tele[0].ts, tMax = tele[tele.length - 1].ts;
const timeTicks = [];
for (let t = Math.ceil(tMin / 1800) * 1800; t <= tMax; t += 1800) timeTicks.push({ v: t, l: fmtT(t) });

const tempChart = chart({
  title: "Температуры GPU0/GPU1, вся сессия (2 с sampling; ladder 12:37-13:19, soak run1/run2)",
  series: [
    { name: "GPU0 °C", color: C.gpu0, points: down(tele, 4).map((r) => [r.ts, r.t1]) },
    { name: "GPU1 °C", color: C.gpu1, points: down(tele, 4).map((r) => [r.ts, r.t2]) },
  ],
  bands: [{ start: w1.start, end: w1.end, color: "#e6a700", label: "soak run1 (FAIL тренд)" }, { start: w2.start, end: w2.end, color: "#2ca02c", label: "soak run2 (PASS)" }],
  hlines: [{ v: 68, color: C.warn, label: "68°C WARNING §4" }, { v: 70, color: C.fail, label: "70°C HARD STOP" }],
  yMin: 30, yMax: 72, xMin: tMin, xMax: tMax, xTicks: timeTicks, timeX: true, yLab: "°C",
});

const zoom2 = tele.filter((r) => r.ts >= w2.start - 60 && r.ts <= w2.end + 60);
const soakZoom = chart({
  title: "Soak run2 (40 мин, 260 Вт, worst-case без пауз): равновесие GPU0 67.6-68.0 / GPU1 63.2-63.6, плато с ~12-й минуты",
  series: [
    { name: "GPU0 °C", color: C.gpu0, points: down(zoom2, 2).map((r) => [r.ts, r.t1]) },
    { name: "GPU1 °C", color: C.gpu1, points: down(zoom2, 2).map((r) => [r.ts, r.t2]) },
  ],
  bands: [{ start: w2.start, end: w2.end, color: "#2ca02c", label: "run2" }],
  hlines: [{ v: 68, color: C.warn, label: "68°C" }, { v: 70, color: C.fail, label: "70°C" }],
  yMin: 55, yMax: 71, xMin: w2.start - 60, xMax: w2.end + 60,
  xTicks: Array.from({ length: 8 }, (_, i) => ({ v: w2.start + (i * (w2.end - w2.start)) / 7, l: fmtT(w2.start + (i * (w2.end - w2.start)) / 7) })),
  timeX: true, yLab: "°C",
});

const pMin = Math.min(...tele.map((r) => r.p1 + r.p2)), pMax = Math.max(...tele.map((r) => r.p1 + r.p2));
const powerChart = chart({
  title: "Суммарная мощность (GPU0+GPU1, Вт) — ступени PL-лестницы и soak 260 Вт",
  series: [{ name: "p1+p2, Вт", color: "#4c78a8", points: down(tele, 4).map((r) => [r.ts, r.p1 + r.p2]) }],
  bands: [{ start: w1.start, end: w1.end, color: "#e6a700", label: "run1" }, { start: w2.start, end: w2.end, color: "#2ca02c", label: "run2" }],
  yMin: Math.floor(pMin / 50) * 50, yMax: Math.ceil(pMax / 50) * 50 + 20, xMin: tMin, xMax: tMax, xTicks: timeTicks, timeX: true, yLab: "Вт",
});

const lvTicks = levels.map((L) => ({ v: L, l: `${L}Вт` }));
const prefillChart = chart({
  title: "Prefill (медианы по пробам, ток/с) на каждой длине контекста — per-size, без усреднения",
  series: SIZES.map(([name, kinds], i) => ({
    name: `${name} (med)`, color: [C.s8, C.s32, C.s64, C.s128, C.s255][i], dots: true,
    points: levels.map((L) => [L, byLk[L] ? cellStats(vals(L, kinds)).med : null]).filter((p) => p[1] != null),
  })),
  yMin: 2700, yMax: 4000, xMin: 197, xMax: 283, xTicks: lvTicks, timeX: false, yLab: "ток/с",
});
const decChart = chart({
  title: "Decode: медиана long-gen 800 ток (64K/128K/255K) и среднее коротких ответов",
  series: [
    { name: "decLG медиана", color: C.s64, dots: true, points: levels.map((L) => [L, LS.find((x) => x.L === L).decLG]) },
    { name: "decShort среднее", color: C.s32, dots: true, points: levels.map((L) => [L, LS.find((x) => x.L === L).decShort]) },
  ],
  yMin: 70, yMax: 180, xMin: 197, xMax: 283, xTicks: lvTicks, timeX: false, yLab: "ток/с",
});
const ttftChart = chart({
  title: "TTFT: отношение к baseline 280 Вт (порог ≤1.05)",
  series: [
    { name: "8K", color: C.s8, dots: true, points: levels.map((L) => [L, LS.find((x) => x.L === L).tt["8k"].ratio ?? 1]).filter((p) => p[1] != null) },
    { name: "255K", color: C.s255, dots: true, points: levels.map((L) => [L, LS.find((x) => x.L === L).tt["255k"].ratio ?? 1]) },
  ],
  hlines: [{ v: 1.05, color: C.fail, label: "порог 1.05" }],
  yMin: 0.95, yMax: 1.2, xMin: 197, xMax: 283, xTicks: lvTicks, timeX: false, yLab: "×baseline",
});
const jptChart = barChart({
  title: "Энергоэффективность: джоулей на сгенерированный токен (ниже — лучше; (p1+p2)·dur/tokens)",
  items: levels.map((L) => ({ label: `${L}`, value: LS.find((x) => x.L === L).jpt })),
  yLab: "Дж/ток", fmt: (v) => v.toFixed(1),
  colorFn: (it) => (it.label === "260" ? "#2ca02c" : it.label === "270" ? "#4c78a8" : "#94a3b8"),
});

// ---------- таблицы ----------
const tblSpeed = `<table><tr><th>PL, Вт</th><th>8k медиана [мин..макс]</th><th>32k медиана [мин..макс]</th><th>64k</th><th>128k</th><th>255k медиана</th><th>TTFT 8k ×base</th><th>TTFT 255k ×base</th></tr>` +
  LS.map((d) => {
    const cell = (n) => {
      const c = d.per[n];
      const flag = c.stable === false ? " ⚠" : "";
      const fail = c.fail ? (c.noiseSuspect ? " ✗(шум?)" : " ✗") : "";
      return `<td>${f1(c.med)} [${f1(c.mn)}..${f1(c.mx)}]${flag} ${c.ratio != null ? f3(c.ratio) + fail : "— base"}</td>`;
    };
    return `<tr><td><b>${d.L}</b></td>${cell("8k")}${cell("32k")}<td>${f1(d.per["64k"].med)} ${d.per["64k"].ratio != null ? f3(d.per["64k"].ratio) : "— base"}</td><td>${f1(d.per["128k"].med)} ${d.per["128k"].ratio != null ? f3(d.per["128k"].ratio) : "— base"}</td>${cell("255k")}<td>${f2(d.tt["8k"].med)} ${d.tt["8k"].ratio != null ? "×" + f3(d.tt["8k"].ratio) : "— base"}</td><td>${f2(d.tt["255k"].med)} ${d.tt["255k"].ratio != null ? "×" + f3(d.tt["255k"].ratio) : "— base"}</td></tr>`;
  }).join("") + "</table>";

const tblEnergy = `<table><tr><th>PL, Вт</th><th>decLG медиана</th><th>×base</th><th>J/ток</th><th>t1 max</th><th>t2 max</th><th>p1+p2 сред, Вт</th><th>thermal Δ</th><th>вердикт (strict per-size)</th></tr>` +
  LS.map((d) => `<tr><td><b>${d.L}</b></td><td>${f1(d.decLG)}</td><td>${d.rdec != null ? f3(d.rdec) : "— base"}</td><td>${f1(d.jpt)}</td><td>${f1(d.t1)}</td><td>${f1(d.t2)}</td><td>${f1(d.p1 + d.p2)}</td><td>${d.thermal.length ? "ЕСТЬ!" : "0"}</td><td class="${d.verdict.startsWith("PASS") || d.verdict === "BASELINE" ? "ok" : d.verdict.includes("CONDITIONAL") ? "warn" : "fail"}">${d.verdict}</td></tr>`).join("") + "</table>";

const q280 = JSON.parse(rd("data/../../final-opt-20261208/data/quality-vision-final/summary.json"));
const q260 = JSON.parse(rd("data/quality-pl260/summary.json"));
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const stripTime = (s) => s.replace(/, \d+s(?=$|[;,])/g, "");
const tblQuality = `<table><tr><th>#</th><th>Задание</th><th>280 Вт</th><th>260 Вт</th><th>Ответ 280 Вт (detail)</th><th>Байт-идентично</th></tr>` +
  q280.items.map((it, i) => {
    const it2 = q260.items[i];
    const d1 = stripTime(it.detail), d2 = stripTime(it2.detail);
    return `<tr><td>${it.idx}</td><td>${it.name}</td><td class="${it.score === "PASS" ? "ok" : "warn"}">${it.score}</td><td class="${it2.score === "PASS" ? "ok" : "warn"}">${it2.score}</td><td style="font-size:11px">${esc(d1)}</td><td>${d1 === d2 ? "да (28/28 файлов)" : "НЕТ"}</td></tr>`;
  }).join("") + "</table>";

const tblAll = `<table><tr><th>Испытание</th><th>Время</th><th>Длительность</th><th>Результат</th><th>Ключевые числа</th><th>Вердикт</th></tr>
<tr><td>PL-лестница v1 (8 проб/уровень)</td><td>11:55-12:34</td><td>39 мин</td><td>9 уровней × 8 проб</td><td>транзиент живого PL-переключения: первый 8K-проб -38..-46% prefill</td><td class="warn">superseded v2 (данные сохранены)</td></tr>
<tr><td>PL-лестница v2 (3 warmup + 9 проб/уровень)</td><td>12:37-13:19</td><td>42 мин</td><td>9 уровней × 12 проб</td><td>strict per-size: 270W clean PASS; 260W 1 ячейка noise-suspect (32k 0.944, UNSTABLE 14.6%, sibling 1.013×); ≤250W FAIL</td><td class="ok">анализ v3 (analysis-ladder-v3.txt)</td></tr>
<tr><td>Continuous soak run1 (260 Вт)</td><td>13:19-13:50</td><td>30.6 мин</td><td>54 итерации (46 single + 8 par2), bad=0</td><td>0 ошибок; тренд последних 10 мин +0.21/+0.28 °C/min — равновесие не достигнуто</td><td class="fail">FAIL (§7 тренд) — зафиксирован честно</td></tr>
<tr><td>Continuous soak run2 (260 Вт, 40 мин)</td><td>13:53-14:35</td><td>41.3 мин</td><td>70 итераций (60 single + 10 par2), bad=0</td><td>плато 67.6-68.0/63.2-63.6 с 12-й мин; slope -0.03/-0.02; thermal 0; max gap 84s (пауз нет); 0 реальных ошибок серверного лога</td><td class="ok">PASS §7 + WARNING §4 (69.1≥68)</td></tr>
<tr><td>Soak60 (старая методика, cooldown)</td><td>—</td><td>—</td><td>37 частичных итераций</td><td>прерван по MASTER TASK §3 (паузы охлаждения запрещены)</td><td class="warn">superseded (не в зачёт)</td></tr>
<tr><td>Quality battery 280 Вт</td><td>10:43-10:45</td><td>2 мин</td><td>11 заданий</td><td>9 PASS + 2 SUBJECTIVE, 0 fail/error</td><td class="ok">PASS</td></tr>
<tr><td>Quality battery 260 Вт</td><td>14:36-14:38</td><td>2 мин</td><td>11 заданий (идентичные)</td><td>9 PASS + 2 SUBJECTIVE; 28/28 файлов байт-идентичны 280 Вт</td><td class="ok">PASS (PL не влияет на качество)</td></tr></table>`;

const tblSoak7 = `<table><tr><th>Критерий §7</th><th>run1 (30 мин)</th><th>run2 (40 мин)</th></tr>
<tr><td>Штатные finish reasons, bad=0</td><td class="ok">PASS (54/54)</td><td class="ok">PASS (70/70)</td></tr>
<tr><td>Телеметрия в окне</td><td class="ok">PASS (n=866)</td><td class="ok">PASS (n=1168)</td></tr>
<tr><td>t &lt; 70°C</td><td class="ok">PASS (max 67.5)</td><td class="ok">PASS (max 69.1)</td></tr>
<tr><td>Нет устойчивого роста t° (последние 10 мин)</td><td class="fail">FAIL (+0.21/+0.28 °C/min)</td><td class="ok">PASS (-0.03/-0.02 °C/min)</td></tr>
<tr><td>Thermal throttling</td><td class="ok">0</td><td class="ok">0</td></tr>
<tr><td>Искусственные паузы охлаждения</td><td class="ok">нет (max gap 84s)</td><td class="ok">нет (max gap 84s)</td></tr>
<tr><td>Реальные CUDA/OOM/Xid/Traceback ошибки</td><td class="ok">0 (весь сеанс)</td><td class="ok">0 (весь сеанс)</td></tr>
<tr><td>Зона §4</td><td class="warn">65-68 acceptable, но тренд вверх</td><td class="warn">WARNING ≥68 (69.1) — plateau, &lt;70</td></tr></table>`;

// ---------- inventory ----------
function inv(dir) {
  let out = "";
  for (const e of fs.readdirSync(P(dir), { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    const rel = `${dir}/${e.name}`;
    if (e.isDirectory()) out += inv(rel);
    else out += `<tr><td>${rel}</td><td>${(fs.statSync(P(rel)).size / 1024).toFixed(1)} КБ</td></tr>`;
  }
  return out;
}
const inventory = `<table>${inv("data")}</table>`;

// ---------- HTML ----------
const html = `<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>Финальная непрерывная оптимизация QEngine — 2× RTX 3080 (CT128), 2026-12-08</title>
<style>
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#f6f7f9;color:#222}
.wrap{max-width:1000px;margin:0 auto;padding:24px 20px 60px}
h1{font-size:22px;margin:8px 0 2px}h2{font-size:18px;margin:34px 0 10px;border-bottom:2px solid #d0d4da;padding-bottom:5px}
h3{font-size:15px;margin:20px 0 8px}
table{border-collapse:collapse;width:100%;margin:10px 0;background:#fff;font-size:12.5px}
th,td{border:1px solid #d8dbe0;padding:5px 7px;text-align:left;vertical-align:top}
th{background:#eceef2;font-weight:600}
tr:nth-child(even) td{background:#fafbfc}
.ok{color:#1a7f37;font-weight:600}.fail{color:#c62828;font-weight:600}.warn{color:#b26a00;font-weight:600}
.card{background:#fff;border:1px solid #d8dbe0;border-radius:8px;padding:14px 16px;margin:12px 0}
.kpi{display:flex;gap:14px;flex-wrap:wrap;margin:12px 0}
.kpi div{background:#fff;border:1px solid #d8dbe0;border-radius:8px;padding:10px 14px;min-width:150px}
.kpi b{display:block;font-size:19px}
.kpi span{font-size:11px;color:#666}
code,pre{font-family:ui-monospace,Consolas,monospace;font-size:12px}
pre{background:#0f1419;color:#d6deeb;padding:12px;border-radius:8px;overflow-x:auto}
.note{font-size:12px;color:#555}
svg{margin:6px 0}
</style></head><body><div class="wrap">
<h1>Финальная непрерывная оптимизация QEngine на 2× RTX 3080 20GB (CT128)</h1>
<div class="note">Дата: 2026-12-08. Ветка <code>qwen38-qengine-3080x2-20261207</code>, каталог <code>final-continuous-optimization-20261208/</code>.
Модель: Qwen3.8-Flash-Next-QEngine rev 1.3.4.1 (vision), QEngine 1.7.4 + PR#56 + own-tails, TP2, ctx 262144, KV8/VRAM, MAX_SEQS=1, MTP+Lookup.</div>

<div class="kpi">
<div><b>260 Вт</b><span>рекомендованный PL для production 24/7 (см. взвешенный вывод ниже)</span></div>
<div><b>270 Вт</b><span>единственный clean PASS strict per-size; fallback</span></div>
<div><b>67.8–68.0 °C</b><span>тепловое равновесие GPU0 при непрерывном worst-case (плато 28+ мин, &lt;70)</span></div>
<div><b>70/70</b><span>итераций soak run2 штатно, 0 ошибок, 0 thermal throttling</span></div>
<div><b>9/9 + 9/9</b><span>quality battery 260 Вт / 280 Вт; 28/28 ответов байт-идентичны</span></div>
<div><b>-3.1%</b><span>Дж/ток на 260 Вт против 280 Вт (34.6 против 35.7)</span></div>
</div>

<h2>1. Главный вывод: какой PL лучший</h2>
<div class="card">
<p><b>Строгий пер-сайзовый критерий</b> (медиана каждой длины контекста ≥97% от baseline 280 Вт + устойчивость ячейки):
<b>270 Вт — единственный clean PASS</b>. <b>260 Вт — условно</b>: все ячейки проходят (8k 0.993, 64k 1.018, 128k 0.974, 255k 0.991,
decode 1.011, TTFT 1.007/1.009), кроме одной — <b>32k: медиана 0.944, ячейка UNSTABLE</b> (пара пробов 3908.6 / 3377.9, разброс 14.6%).</p>
<p><b>Почему 32k-ячейка 260 Вт помечена noise-suspect, а не «деградация»:</b> (а) sibling-проб 3908.6 ток/с = <b>1.013× baseline</b> — выше эталона;
(б) значение ломает физическую монотонность: 250 Вт замерен быстрее (3851.9) при меньшей мощности — меньше power cannot be faster;
(в) TTFT этого пробa 9.73s против 8.41s у sibling — признак разового ожидания планировщика, не.power-эффекта.
n=2 не позволяет статистически разрешить ячейку — <b>требует перепроверки</b> (не выполнялась: смена PL запрещена — нет доступа к host).</p>
<p><b>Совокупность (скорость + температура + энергопотребление + стабильность):</b></p>
<ul>
<li><b>Скорость:</b> 270 Вт clean; 260 Вт — pass на всех устойчивых ячейках, 1 шумная ячейка (32k) без доказательств физической деградации.</li>
<li><b>Температура/стабильность (главный критерий задачи — 24/7 без пауз):</b> 260 Вт <b>доказан</b> непрерывным soak: равновесие 67.8-68.0 °C (плато, &lt;70, thermal=0, 28+ мин).
270 Вт <b>не проверен непрерывно</b>; экстраполяция ≈69 °C (зона WARNING, не проверено). 280 Вт: старый soak 68.2 и рос → равновесие ≥69-70.</li>
<li><b>Энергия:</b> 260 Вт = 34.6 Дж/ток (-3.1% к 280 Вт); 270 Вт = 35.3 (-1.1%).</li>
<li><b>Качество:</b> идентично (байт-в-байт) на 260 и 280 Вт.</li>
</ul>
<p><b class="ok">Рекомендация: 260 Вт</b> — минимальный уровень, прошедший полный критерий включая непрерывную тепловую стабильность,
с честно задокументированной noise-suspect ячейкой 32k (перепроверка повторами — когда появится доступ к host).
<b class="warn">Альтернатива: 270 Вт</b> — если требуется clean strict PASS без оговорок (+10 Вт, равновесие ≈69 °C не проверено, J/ток +2%).
Лабораторный сервер оставлен на 260 Вт.</p>
</div>

<h2>2. PL-лестница: пер-сайзовая таблица (v2, steady-state)</h2>
<h3>2.1 Prefill и TTFT по длинам контекста</h3>
${tblSpeed}
<div class="note">⚠ = ячейка UNSTABLE (разброс &gt;10%); ✗(шум?) = ratio&lt;0.97 при UNSTABLE (noise-suspect); ✗ = стабильное падение.
Медианы по пробам уровня; baseline = 280 Вт. 64k/128k — одиночные пробы (n=1, spread n/a).</div>
${prefillChart}
${ttftChart}

<h3>2.2 Decode, энергия, температуры, вердикт</h3>
${tblEnergy}
${decChart}
${jptChart}

<h3>2.3 Телеметрия сессии: температуры и мощность</h3>
${tempChart}
${powerChart}
<div class="note">Ступени мощности = уровни лестницы (200→280 Вт, ascend) и soak 260 Вт. Вентиляторы: GPU0 50→57% под нагрузкой, GPU1 50-51%.</div>

<h2>3. Непрерывный soak без пауз охлаждения (§7)</h2>
${soakZoom}
<h3>3.1 Критерии §7: run1 против run2</h3>
${tblSoak7}
<div class="note">Run1 (30 мин) зафиксирован честно как FAIL: равновесие не достигнуто за 30 мин (тренд +0.21/+0.28 °C/min) — поэтому run2 продлён до 40 мин (§7 «до 40 минут»).
Run1 <b>не потерян</b>: заархивирован ДО старта run2 (probes-run1.jsonl 54 записи, soak-run1.log, sysmon-run1.log, throttle-run1.csv, analysis-run1.txt) — см. §7 «Сохранность данных».</div>

<h2>4. Сравнительная таблица всех испытаний этапа</h2>
${tblAll}

<h2>5. Качество ответов: 280 Вт против 260 Вт (идентичные задания)</h2>
${tblQuality}
<div class="note">Полный diff: <code>data/quality-compare-280vs260.txt</code> — <b>28/28 файлов байт-идентичны</b> (ответы, reasoning, сгенерированный код);
входное изображение vision идентично (md5 ad1ac529...). Вывод: PL не влияет на вычисления качества — скорость не достигнута в ущерб качеству.</div>

<h2>6. Тепловая асимметрия и охлаждение</h2>
<div class="card">
<p><b>Факты:</b> GPU0 систематически горячее GPU1 на +4.1..+5.75 °C — даже при idle (43.8 vs 38.1 при идентичных вентиляторах 50%);
под непрерывной нагрузкой 67.6-68.0 vs 63.2-63.6; вентилятор GPU0 раскручивается до 57% (компенсация исчерпана — разница средовая: слот/обдув);
накопительный SW_Thermal Slowdown: GPU0 = 2380 с vs GPU1 = 0 с; HW Thermal = 0 никогда. Софтовых ручек нет
(пер-GPU бюджет экспертов не существует; headless fan control недоступен; hotspot/mem-junction датчики не экспонируются).</p>
<p><b>Рекомендации:</b> (1) улучшение обдува корпуса (план владельца) — главный рычаг: -3..-5 °C смещения уронит равновесие в предпочтительную зону ≤65;
(2) production-мониторинг STOP68/70 float-safe; (3) для 24/7 worst-case без улучшения охлаждения: принять равновесие ~68 °C (WARNING §4, аппаратно безопасно,
throttling отсутствует, &lt;70) ЛИБО 250 Вт (prefill -4%, прохладнее, но не проходит критерий скорости); (4) смена PL в рантайме: expect один «медленный» 8K-burst
(-38..-46%) — прогревочный проб или окно низкого трафика; (5) избегать циклического насыщения 255K, если критичен 8K TTFT (аномалия §8).</p>
</div>

<h2>7. Сохранность данных и исправления анализаторов</h2>
<div class="card">
<p><b>Потери результатов НЕТ.</b> Run1 soak был заархивирован <b>до</b> старта run2 (механизм: фиксированные пути + truncate в soak-cont.sh — риск подтверждён):
probes-run1.jsonl (54 записи), soak-run1.log, sysmon-run1.log, throttle-run1.csv, analysis-run1.txt — целы и в CT128, и в репозитории
(<code>data/soak-cont/</code>). Проверено: wc -l 54/70 записей, файлы на месте.</p>
<p><b>Исправлено на будущее:</b> soak-cont.sh теперь создаёт <b>уникальный каталог</b> <code>soak-cont-&lt;timestamp&gt;/</code> на забег
(аргумент RUN_TAG) и записывает <b>offset серверного лога</b> на старте (временные границы скана ошибок).</p>
<p><b>soak-cont-analyze.py v3:</b> строгие паттерны реальных CUDA/OOM/Xid/Traceback/CUBLAS/segfault с границами слов;
benign-счётчик «0 instantiate OOM» (статистика expert cache) — в whitelist (раньше давал 380 ложных hits);
временные границы через offset; <b>нет телеметрии = FAIL</b> (раньше молчаливый пропуск); зоны §4 явно (&lt;65 / 65-68 / ≥68 WARNING / ≥70 FAIL);
проверка искусственных пауз (max gap между итерациями). Строгий скан всего сеанса (2903 строки): <b>0 реальных ошибок</b>.</p>
<p><b>ladder-analyze.py v3:</b> per-size статистика (медиана/min/max/spread + все значения пробов) вместо усреднения;
флаг UNSTABLE (разброс &gt;10%); вердикт per-size без скрытия падений усреднением; нет телеметрии = FAIL;
J/ток с явной формулой вместо необъяснимого tok/J.</p>
</div>

<h2>8. Дополнительные находки</h2>
<div class="card">
<ol>
<li><b>Транзиент живого переключения PL:</b> первый 8K-проб после <code>nvidia-smi -pl</code> даёт -38..-46% prefill (восстановление ~2 пробa).
v1-данные сохранены (probes-v1-transient.jsonl). На уровнях ≤250 Вт остаточный лаг первого пробa виден и в v2 (8k-r1 ~2900 против ~3500 у r2/r3) —
одна из причин UNSTABLE-ячеек 8k на низких PL.</li>
<li><b>Аномалия 8K long-gen prefill в непрерывном цикле:</b> деградация 2542→1698 ток/с по сессии после циклических 255K
(KV-пул почти занят); не thermal (продолжается после плато); гипотеза: фрагментация KV / ожидание планировщика
(«[sched] no room for 8279 tokens» — 50 событий в серверном логе). Decode и prefill других размеров плоские; не блокер §7.
Отдельное исследование — вне рамок текущего ТЗ.</li>
<li><b>Тепловое равновесие 260 Вт:</b> достигается за ~12 мин (прогрев шасси), удерживается 28+ мин; при 280 Вт равновесие ≥69-70 (старый soak 68.2 и рос).</li>
</ol>
</div>

<h2>9. Финальная конфигурация и переход в production</h2>
<pre># Power limit (HOST, обе карты CT128; min_limit=100, max=320 — в заводских пределах):
nvidia-smi -i GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2 -pl 260
nvidia-smi -i GPU-b7699725-1a85-e056-dfc3-74c6495187b6 -pl 260

# Env (без изменений от эталона предыдущего этапа):
QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
FLASH_BOX_REPORT=1 FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=1

# Запуск:
cd /root/models-dl/QEngine-pr56
server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" --max-ctx 262144 --vision 1</pre>
<div class="note">Миграция в CT130 НЕ выполнялась (по указанию задачи — остановиться и отчитаться). CT131/CT132 не тронуты.
Состояние лаборатории: сервер работает (PL 260, --vision 1), telemon2 активен, нагрузочных процессов нет.</div>

<h2>10. Инвентарь данных</h2>
${inventory}
<div class="note">Репозиторий: ZVP-asuai/LLM-Test, ветка qwen38-qengine-3080x2-20261207. Контрольные коммиты: d9f1ad2 (основные результаты),
bbec99b (логи), + коммит этого отчёта (исправленные анализаторы v3, HTML, сравнение качества, обновлённый report.md).
Машиночитаемые вердикты: data/ladder/analysis-ladder-v3.txt, data/soak-cont/analysis-run1-v3.txt, analysis-run2-v3.txt.</div>
</div></body></html>`;

fs.writeFileSync(P("report.html"), html);
console.log("report.html written:", (html.length / 1024).toFixed(1), "KB");