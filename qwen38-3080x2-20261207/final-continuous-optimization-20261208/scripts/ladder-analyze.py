#!/usr/bin/env python3
# ladder-analyze.py — анализ PL-лестницы (§6): статистика по уровням, критерий 97% vs baseline,
# throttle-дельты, телеметрия по окнам уровней. Запуск: python3 ladder-analyze.py [dir]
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
K8 = ["8k-r1", "8k-r2", "8k-r3"]
K32 = ["32k-r1", "32k-r2"]
K255 = ["255k-r1", "255k-lg"]
SH = K8 + K32 + ["255k-r1"]
ALLK = K8 + K32 + ["64k-lg", "128k-lg"] + K255

def mean(rs, k):
    return sum(r[k] for r in rs) / len(rs) if rs else None

base = 280 if 280 in levels else (levels[0] if levels else None)
print(f"probes={len(recs)} levels={levels} baseline={base}W")
print()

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

# --- per-level table ---
def size_pref(L, kinds):
    rs = [r for k in kinds for r in by.get((L, k), [])]
    return mean(rs, "prefill_tok_s")

def size_ttft(L, kinds):
    rs = [r for k in kinds for r in by.get((L, k), [])]
    return mean(rs, "ttft_s")

print(f"{'PL':>4} {'n':>2} {'pref8k':>7} {'pref32k':>8} {'pref255':>7} {'ttft8k':>6} {'ttft255':>7} "
      f"{'decLGmed':>8} {'decShort':>8} {'rPref':>6} {'rDec':>5} {'rTTFT':>6} {'t1max':>6} {'t2max':>6} "
      f"{'p1avg':>6} {'p2avg':>6} {'thr':>10} {'rc':>4}")
rows_out = {}
for L in levels:
    n = sum(len(by.get((L, k), [])) for k in ALLK)
    p8 = size_pref(L, K8); p32 = size_pref(L, K32)
    p255 = size_pref(L, K255)
    t8 = size_ttft(L, K8); t255 = size_ttft(L, K255)
    lg_rs = [r for k in LG for r in by.get((L, k), [])]
    dec_lg = median([r["decode_tok_s"] for r in lg_rs]) if lg_rs else None
    sh_rs = [r for k in SH for r in by.get((L, k), [])]
    dec_sh = mean(sh_rs, "decode_tok_s")
    t1, t2, p1, p2, f1, f2 = tele_stats(L)
    thr = throttle_delta(L)
    rcs = phase_rc.get(L, [])
    # ratios vs baseline
    rPref = rDec = rTTFT = None
    if base and base != L:
        bp8 = size_pref(base, K8); bp32 = size_pref(base, K32)
        bp255 = size_pref(base, K255)
        blg = [r for k in LG for r in by.get((base, k), [])]
        bdec_lg = median([r["decode_tok_s"] for r in blg]) if blg else None
        bt8 = size_ttft(base, K8); bt255 = size_ttft(base, K255)
        ratios_p = [x / y for x, y in [(p8, bp8), (p32, bp32), (p255, bp255)] if x and y]
        rPref = sum(ratios_p) / len(ratios_p) if ratios_p else None
        rDec = dec_lg / bdec_lg if dec_lg and bdec_lg else None
        ratios_t = [x / y for x, y in [(t8, bt8), (t255, bt255)] if x and y]  # level/base (>1 = медленнее)
        rTTFT = sum(ratios_t) / len(ratios_t) if ratios_t else None
    thr_s = ",".join(f"{k}+{v:.0f}s" for k, v in thr.items()) or "-"
    fmt = lambda v, w, f2s="%7.1f": (f2s % v) if v is not None else " " * (w - 1) + "-"
    print(f"{L:>4} {n:>2} {fmt(p8,7)} {fmt(p32,8,'%8.1f')} {fmt(p255,7)} {fmt(t8,6,'%6.2f')} {fmt(t255,7,'%7.2f')} "
          f"{fmt(dec_lg,8)} {fmt(dec_sh,8)} {fmt(rPref,6,'%6.3f')} {fmt(rDec,5,'%5.3f')} {fmt(rTTFT,6,'%6.3f')} "
          f"{fmt(t1,6)} {fmt(t2,6)} {fmt(p1,6)} {fmt(p2,6)} {thr_s:>10} {','.join(map(str,rcs)):>4}")
    rows_out[L] = dict(n=n, p8=p8, p32=p32, p255=p255, t8=t8, t255=t255, dec_lg=dec_lg,
                       dec_sh=dec_sh, rPref=rPref, rDec=rDec, rTTFT=rTTFT,
                       t1=t1, t2=t2, p1=p1, p2=p2, thr=thr, rc=rcs)

# --- verdict per level (§6 criteria) ---
print("\n--- verdict (§6: prefill>=97%, decode>=97% median LG, TTFT<=1.05x, no THERMAL throttle, t<68) ---")
passed = []
for L in levels:
    d = rows_out[L]
    ok_p = d["rPref"] is None or d["rPref"] >= 0.97  # baseline itself: None
    ok_d = d["rDec"] is None or d["rDec"] >= 0.97
    ok_t = d["rTTFT"] is None or d["rTTFT"] <= 1.05
    thr_thermal = {k: v for k, v in d["thr"].items() if "Thermal" in k}
    ok_thr = not thr_thermal  # SW_PowerCap delta = штатная работа PL, не дефект
    ok_temp = (d["t1"] is None or d["t1"] < 68) and (d["t2"] is None or d["t2"] < 68)
    full = bool(d["rc"]) and all(r == 0 for r in d["rc"])
    ok = ok_p and ok_d and ok_t and ok_thr and ok_temp and full
    if ok:
        passed.append(L)
    pc = {k: v for k, v in d["thr"].items() if "PowerCap" in k}
    pc_s = ",".join(f"{k}+{v:.0f}s" for k, v in pc.items()) or "no-cap-delta"
    print(f"  {L}W: prefill={'OK' if ok_p else 'FAIL'} decode={'OK' if ok_d else 'FAIL'} "
          f"ttft={'OK' if ok_t else 'FAIL'} thermal={'OK' if ok_thr else 'FAIL'} "
          f"temp={'OK' if ok_temp else 'FAIL'} complete={'OK' if full else 'PARTIAL'} => {'PASS' if ok else 'fail'}  [{pc_s}]")
if passed:
    print(f"\nRECOMMEND: lowest passing PL = {min(passed)}W (of tested {levels})")
else:
    print("\nRECOMMEND: no level passes all criteria — see report")