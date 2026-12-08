#!/usr/bin/env python3
# ladder-analyze.py v3 (2026-12-08) — анализ PL-лестницы (§6).
# Исправления по указанию владельца 2026-12-08 (п.5):
#  1) пер-сайзовая статистика: медиана/min/max/spread + ВСЕ значения пробов — усреднение не скрывает выбросы;
#  2) флаг неустойчивой ячейки: spread>10% (n>=3) или разница пары >10% (n=2) => UNSTABLE (выброс виден);
#  3) вердикт PER-SIZE: отношение медиан к baseline (>=0.97); неустойчивые ячейки помечаются отдельно,
#     провал медианы при UNSTABLE = "noise-suspect" (требует перепроверки, не скрывается и не приравнивается к физике);
#  4) НЕТ телеметрии = FAIL (раньше: молчаливый OK); зоны t° §4: <65 предпочтительно / 65-68 допустимо /
#     >=68 WARNING / >=70 FAIL (hard stop);
#  5) энергометрика J/token (явная формула: (p1avg+p2avg)*duration/tokens) вместо необъяснимого tok/J.
# Запуск: python3 ladder-analyze.py [dir]
import json, re, sys
from collections import defaultdict
from statistics import median
from datetime import datetime

D = sys.argv[1] if len(sys.argv) > 1 else "/root/qe-lab/results/pl-ladder-20261208"

def iso2ts(s):
    return datetime.fromisoformat(s).timestamp()

# --- phases.log: окна уровней и rc ---
phase_start = {}
phase_end = {}
phase_rc = defaultdict(list)
cur_level = None
with open(f"{D}/phases.log") as f:
    for line in f:
        m = re.match(r"(\S+) PHASE_START level=(\d+)", line)
        if m:
            cur_level = int(m.group(2)); phase_start[cur_level] = iso2ts(m.group(1)); continue
        m = re.match(r"(\S+) PHASE_DONE level=(\d+)", line)
        if m:
            L = int(m.group(2)); phase_end[L] = iso2ts(m.group(1)); phase_rc[L].append(0); cur_level = None; continue
        m = re.match(r"(\S+) pl-(\d+)-\S+ rc=(\d+)", line)
        if m:
            L = int(m.group(2)); phase_rc[L].append(int(m.group(3)))
            if cur_level == L:
                phase_end[L] = max(phase_end.get(L, 0), iso2ts(m.group(1)))
            continue
        m = re.match(r"(\S+) STOP68_EARLY_EXIT level=(\d+)", line)
        if m:
            L = int(m.group(2)); phase_rc[L].append(3)
            if cur_level == L:
                phase_end[L] = max(phase_end.get(L, 0), iso2ts(m.group(1)))
            continue
        m = re.match(r"(\S+) (STOP70_ABORT|HARD70_ABORT)", line)
        if m and cur_level:
            phase_rc[cur_level].append(10)

# --- probes ---
recs = []
with open(f"{D}/probes.jsonl") as f:
    for line in f:
        line = line.strip()
        if line:
            recs.append(json.loads(line))

by = defaultdict(list)
for r in recs:
    m = re.match(r"pl-(\d+)-(.+)$", r.get("tag", ""))
    if m:
        by[(int(m.group(1)), m.group(2))].append(r)

levels = sorted({L for L, _ in by})
SIZES = [("8k", ["8k-r1", "8k-r2", "8k-r3"]), ("32k", ["32k-r1", "32k-r2"]),
         ("64k", ["64k-lg"]), ("128k", ["128k-lg"]), ("255k", ["255k-r1", "255k-lg"])]
LG = ["64k-lg", "128k-lg", "255k-lg"]
ALLK = ["8k-r1", "8k-r2", "8k-r3", "32k-r1", "32k-r2", "64k-lg", "128k-lg", "255k-r1", "255k-lg"]

base = 280 if 280 in levels else (levels[0] if levels else None)
print(f"probes={len(recs)} levels={levels} baseline={base}W")
print("v3: per-size median/spread/outlier-aware; no-telemetry=FAIL; J/token explicit\n")

# --- телеметрия ---
tele = []
try:
    with open(f"{D}/telemetry2.csv") as f:
        next(f)
        for line in f:
            p = line.strip().split(",")
            if len(p) < 17:
                continue
            try:
                tele.append((float(p[0]), float(p[1]), float(p[2]), float(p[7]),
                             float(p[9]), float(p[10]), float(p[15])))
            except ValueError:
                continue
except FileNotFoundError:
    pass

def tele_stats(L):
    s = phase_start.get(L)
    if s is None:
        return (None,) * 6
    e = phase_end.get(L, s)
    rows = [r for r in tele if s - 5 <= r[0] <= e + 30]
    if not rows:
        return (None,) * 6
    return (max(r[1] for r in rows), max(r[4] for r in rows),
            sum(r[2] for r in rows) / len(rows), sum(r[5] for r in rows) / len(rows),
            sum(r[3] for r in rows) / len(rows), sum(r[6] for r in rows) / len(rows))

# --- throttle deltas per level ---
th = defaultdict(list)
try:
    with open(f"{D}/throttle-counters.csv") as f:
        for line in f:
            p = line.strip().split(",")
            if len(p) < 4:
                continue
            th[(p[1], p[2])].append((int(p[0]), int(p[3])))
except FileNotFoundError:
    pass

def throttle_delta(L):
    s = phase_start.get(L)
    if s is None:
        return {}
    e = phase_end.get(L, s)
    out = {}
    for (g, name), lst in th.items():
        vals = [v for ts, v in lst if s - 5 <= ts <= e + 60]
        if len(vals) >= 2:
            d = max(vals) - min(vals)
            if d > 0:
                out[f"GPU{g}:{name}"] = d / 1e6
    return out

# --- per-size статистика ---
def size_vals(L, kinds, key="prefill_tok_s"):
    return [r[key] for k in kinds for r in by.get((L, k), [])]

def cell_stats(vals):
    """Возвращает (med, mn, mx, spread%, stable). stable: spread<=10% (n>=3) или пара<=10% (n=2) или n=1 (n/a)."""
    if not vals:
        return None
    med = median(vals); mn = min(vals); mx = max(vals)
    spread = (mx - mn) / med * 100 if med else 0.0
    if len(vals) == 1:
        stable = None  # n/a: одиночный замер
    elif len(vals) == 2:
        stable = spread <= 10.0
    else:
        stable = spread <= 10.0
    return (med, mn, mx, spread, stable)

def temp_zone(t):
    if t is None:
        return "NO-TELEMETRY(FAIL)"
    if t >= 70:
        return "FAIL(>=70 hard stop)"
    if t >= 68:
        return "WARNING(>=68 §4)"
    if t >= 65:
        return "acceptable(65-68)"
    return "OK(<65 preferred)"

# --- baseline per-size ---
base_cell = {}
base_ttft = {}
base_dec = {}
if base:
    for name, kinds in SIZES:
        base_cell[name] = cell_stats(size_vals(base, kinds))
        base_ttft[name] = median(size_vals(base, kinds, "ttft_s")) if size_vals(base, kinds, "ttft_s") else None
    lg_vals = size_vals(base, LG, "decode_tok_s")
    base_dec = median(lg_vals) if lg_vals else None

print(f"{'PL':>4} | {'size':>4} {'n':>2} {'med':>7} {'min':>7} {'max':>7} {'spr%':>5} {'ratio':>6} {'stable':>6} | verdict")
level_rows = {}
for L in levels:
    cells = {}
    for name, kinds in SIZES:
        vals = size_vals(L, kinds)
        cs = cell_stats(vals)
        cells[name] = cs
        if cs is None:
            print(f"{L:>4} | {name:>4} {'0':>2}        — нет пробов")
            continue
        med, mn, mx, spread, stable = cs
        bmed = base_cell.get(name, (None,))[0] if base != L else None
        ratio = (med / bmed) if (bmed and base != L) else None
        if base == L:
            verdict = "BASELINE"
        elif ratio is None:
            verdict = "no-baseline"
        elif ratio >= 0.97:
            verdict = "ok(n=1)" if stable is None else ("ok" if stable else "ok-but-UNSTABLE-cell")
        else:
            verdict = "FAIL" + ("(noise-suspect: UNSTABLE)" if not stable else "(stable-drop)")
        spr_s = f"{spread:5.1f}" if len(vals) > 1 else "  n/a"
        st_s = {True: "STABLE", False: "UNSTABLE", None: "n/a"}[stable]
        rt_s = f"{ratio:6.3f}" if ratio is not None else "   ---"
        vals_s = "[" + " ".join(f"{v:.1f}" for v in sorted(vals)) + "]"
        print(f"{L:>4} | {name:>4} {len(vals):>2} {med:7.1f} {mn:7.1f} {mx:7.1f} {spr_s} {rt_s} {st_s:>6} | {verdict}  {vals_s}")
    # TTFT per size (8k, 255k)
    tt = {}
    for name, kinds in (("8k", ["8k-r1", "8k-r2", "8k-r3"]), ("255k", ["255k-r1", "255k-lg"])):
        tv = size_vals(L, kinds, "ttft_s")
        tt[name] = median(tv) if tv else None
    t_s = []
    for name in ("8k", "255k"):
        bt = base_ttft.get(name) if base != L else None
        r = (tt[name] / bt) if (tt[name] and bt and base != L) else None
        t_s.append(f"ttft{name}={tt[name]:.2f}s" + (f" r={r:.3f}" if r else ""))
    # decode LG
    dvals = size_vals(L, LG, "decode_tok_s")
    dmed = median(dvals) if dvals else None
    rdec = (dmed / base_dec) if (dmed and base_dec and base != L) else None
    d_s = f"decLG={dmed:.1f}" + (f" r={rdec:.3f}" if rdec else "") + (" [" + " ".join(f"{v:.1f}" for v in dvals) + "]" if dvals else "")
    # temp/power/energy/throttle/rc
    t1, t2, p1, p2, f1, f2 = tele_stats(L)
    thr = throttle_delta(L)
    rcs = phase_rc.get(L, [])
    tokens = sum(r.get("completion_tokens", 0) for k in ALLK for r in by.get((L, k), []))
    dur = (phase_end.get(L, 0) - phase_start.get(L)) if phase_start.get(L) else None
    jpt = ((p1 + p2) * dur / tokens) if (p1 is not None and dur and tokens) else None
    thr_thermal = {k: v for k, v in thr.items() if "Thermal" in k}
    thr_pc = {k: v for k, v in thr.items() if "PowerCap" in k}
    full = bool(rcs) and all(r == 0 for r in rcs)
    print(f"      |        {' '.join(t_s)} | {d_s}")
    print(f"      | temp t1max={t1 if t1 is not None else '—'} ({temp_zone(t1)}) t2max={t2 if t2 is not None else '—'} ({temp_zone(t2)})")
    print(f"      | power p1={p1 if p1 is not None else '—'} p2={p2 if p2 is not None else '—'} W  J/tok={f'{jpt:.1f}' if jpt else '—'}  tokens={tokens} dur={f'{dur:.0f}s' if dur else '—'}")
    print(f"      | throttle thermal={thr_thermal or '0'} powercap(info)={ {k: round(v) for k, v in thr_pc.items()} or '0'}  rc={rcs} complete={'OK' if full else 'PARTIAL'}")
    # вердикт уровня
    def ratio_of(name):
        c = cells.get(name)
        b = base_cell.get(name)
        if not c or not b or b[0] is None:
            return None
        return c[0] / b[0]
    fails = [name for name, _ in SIZES if base != L and (ratio_of(name) or 1) < 0.97] if base != L else []
    warns = [name for name, _ in SIZES if cells.get(name) and cells[name][4] is False]
    ok_t = all((tt[n] / base_ttft[n] <= 1.05) for n in ("8k", "255k") if tt.get(n) and base_ttft.get(n)) if base != L else True
    ok_dec = (rdec is None) or rdec >= 0.97
    ok_thr = not thr_thermal
    ok_temp = (t1 is not None and t1 < 68) and (t2 is not None and t2 < 68)  # нет телеметрии = FAIL
    noise_suspect = [name for name in fails if cells.get(name) and cells[name][4] is False]
    if base == L:
        lvl_v = "BASELINE"
    elif fails:
        lvl_v = f"FAIL(strict): sizes {fails}" + (f" [noise-suspect: {noise_suspect} — перепроверка нужна]" if noise_suspect else "")
    elif warns:
        lvl_v = f"CONDITIONAL: неустойчивые ячейки {warns} (медианы проходят, но шумные)"
    else:
        lvl_v = "PASS(strict per-size)"
    print(f"      | VERDICT {L}W: ttft={'OK' if ok_t else 'FAIL'} dec={'OK' if ok_dec else 'FAIL'} "
          f"thermal={'OK' if ok_thr else 'FAIL'} temp={'OK' if ok_temp else 'FAIL(no-tele or >=68)'} complete={'OK' if full else 'PARTIAL'} => {lvl_v}")
    print()
    level_rows[L] = dict(cells=cells, tt=tt, dmed=dmed, rdec=rdec, t1=t1, t2=t2, p1=p1, p2=p2,
                         jpt=jpt, thr=thr, rcs=rcs, full=full, fails=fails, warns=warns,
                         ok_t=ok_t, ok_dec=ok_dec, ok_thr=ok_thr, ok_temp=ok_temp, lvl_v=lvl_v)

# --- сводка ---
print("=" * 100)
print("СВОДКА (strict per-size):")
clean_pass = []
conditional = []
failed = []
for L in levels:
    d = level_rows[L]
    if base == L:
        print(f"  {L}W: BASELINE (эталон)")
        continue
    if not d["fails"] and not d["warns"] and d["ok_t"] and d["ok_dec"] and d["ok_thr"] and d["ok_temp"] and d["full"]:
        clean_pass.append(L); tag = "PASS(strict)"
    elif not d["fails"] and d["warns"]:
        conditional.append(L); tag = f"CONDITIONAL (noisy cells: {d['warns']})"
    else:
        failed.append(L); tag = f"FAIL ({d['lvl_v']})"
    print(f"  {L}W: {tag} | J/tok={d['jpt']:.1f}" if d["jpt"] else f"  {L}W: {tag}")
if clean_pass:
    print(f"\nRECOMMEND(strict): lowest clean-passing PL = {min(clean_pass)}W")
print("Примечание: 'noise-suspect' ячейки (UNSTABLE + ratio<0.97) НЕ являются доказательством физической")
print("деградации — требуется перепроверка повторами. Итоговая рекомендация production взвешивает также")
print("непрерывную тепловую стабильность (soak §7) — см. report.md.")