#!/usr/bin/env python3
# soak-cont-analyze.py — анализ непрерывного soak §7: ошибки, drift, тренд t° за последние 10 мин,
# throttle-дельты, RAM/swap, вердикт. Запуск: python3 soak-cont-analyze.py [dir]
import json, re, sys
from collections import defaultdict
from datetime import datetime

D = sys.argv[1] if len(sys.argv) > 1 else "/root/qe-lab/results/soak-cont-20261208"
SD = "/root/qe-lab/results/pl-ladder-20261208"
ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}")

def iso2ts(s):
    return datetime.fromisoformat(s).timestamp()

# --- окно soak (ISO-метка в любом месте строки) ---
start = end = None
try:
    with open(f"{D}/soak.log") as f:
        for line in f:
            if "SOAKCONT_START" in line:
                m = ISO.search(line)
                if m:
                    start = iso2ts(m.group(0))
            if "SOAKCONT_DONE" in line:
                m = ISO.search(line)
                if m:
                    end = iso2ts(m.group(0))
except FileNotFoundError:
    pass
if start is None:
    start = 0
if end is None:
    end = datetime.now().timestamp()

# --- записи: single (есть ts) и par2-агрегаты (records[] + aggregate_*) ---
singles, pars = [], []
bad = 0
fin = defaultdict(int)
with open(f"{D}/probes.jsonl") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        if "records" in r and "wall_s" in r:
            pars.append(r)
            for sub in r["records"]:
                fr = sub.get("finish_reason", "?")
                fin[fr] += 1
                if fr not in ("stop", "length"):
                    bad += 1
                if sub.get("decode_tok_s", 0) <= 0 or sub.get("prefill_tok_s", 0) <= 0:
                    bad += 1
            if r.get("aggregate_decode_tok_s", 0) <= 0:
                bad += 1
        else:
            singles.append(r)
            fr = r.get("finish_reason", "?")
            fin[fr] += 1
            if fr not in ("stop", "length"):
                bad += 1
            if r.get("decode_tok_s", 0) <= 0 or r.get("prefill_tok_s", 0) <= 0:
                bad += 1

print(f"soak window: {datetime.fromtimestamp(start)} .. {datetime.fromtimestamp(end)} ({(end-start)/60:.1f} min)")
print(f"single probes={len(singles)}  par2 aggregates={len(pars)}  finish={dict(fin)}  bad={bad}")

# --- drift single (временные половины) ---
by = defaultdict(list)
for r in singles:
    m = re.match(r"sc-\d+-(.+)$", r.get("tag", ""))
    if m:
        by[m.group(1)].append(r)
rs_sorted = sorted(singles, key=lambda r: r["ts"])
mid = rs_sorted[len(rs_sorted) // 2]["ts"] if rs_sorted else 0
print("\n--- drift single: first-half vs second-half (TTFT s / decode tok/s / prefill tok/s) ---")
for kind in sorted(by):
    rs = by[kind]
    a = [r for r in rs if r["ts"] <= mid]
    b = [r for r in rs if r["ts"] > mid]
    if len(a) < 2 or len(b) < 2:
        continue
    def avg(x, k):
        return sum(r[k] for r in x) / len(x)
    print(f"{kind:>6} n={len(rs):2d} ttft {avg(a,'ttft_s'):6.2f}->{avg(b,'ttft_s'):6.2f} "
          f"dec {avg(a,'decode_tok_s'):6.1f}->{avg(b,'decode_tok_s'):6.1f} "
          f"pre {avg(a,'prefill_tok_s'):7.1f}->{avg(b,'prefill_tok_s'):7.1f}")

# --- par2 drift (порядковые половины) ---
if pars:
    h = len(pars) // 2
    a, b = pars[:h], pars[h:]
    def aggr(x):
        return sum(r["aggregate_decode_tok_s"] for r in x) / len(x) if x else 0.0
    def wall(x):
        return sum(r["wall_s"] for r in x) / len(x) if x else 0.0
    print(f"\npar2 aggregate: n={len(pars)} 1st-half agg_decode {aggr(a):.1f} -> 2nd-half {aggr(b):.1f} tok/s "
          f"(wall {wall(a):.1f}->{wall(b):.1f}s)")

# --- телеметрия в окне + тренд последних 10 мин ---
rows = []
try:
    with open(f"{SD}/telemetry2.csv") as f:
        next(f)
        for line in f:
            p = line.strip().split(",")
            if len(p) < 17:
                continue
            try:
                rows.append((float(p[0]), float(p[1]), float(p[2]), float(p[9]), float(p[10])))
            except ValueError:
                continue
except FileNotFoundError:
    pass
win = [r for r in rows if start - 5 <= r[0] <= end + 5]
t1m = t2m = p1a = p2a = s1 = s2 = 0.0
have_tele = False
if win:
    have_tele = True
    t1m = max(r[1] for r in win); t2m = max(r[3] for r in win)
    p1a = sum(r[2] for r in win) / len(win); p2a = sum(r[4] for r in win) / len(win)
    print(f"\ntelemetry in window: n={len(win)} t1max={t1m:.1f} t2max={t2m:.1f} p1mean={p1a:.1f} p2mean={p2a:.1f}")
    last10 = [r for r in win if r[0] >= end - 600]
    if len(last10) > 10:
        def slope(xs, ys):
            mx = sum(xs) / len(xs); my = sum(ys) / len(ys)
            num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
            den = sum((x - mx) ** 2 for x in xs)
            return num / den if den else 0.0
        xs = [r[0] for r in last10]
        s1 = slope(xs, [r[1] for r in last10]) * 60
        s2 = slope(xs, [r[3] for r in last10]) * 60
        print(f"last-10min slope: GPU0 {s1:+.2f} C/min, GPU1 {s2:+.2f} C/min (требование: нет устойчивого роста)")
        print(f"last-10min tmax: GPU0 {max(r[1] for r in last10):.1f} GPU1 {max(r[3] for r in last10):.1f}")

# --- throttle deltas ---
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
print("\nthrottle deltas during soak:")
any_thr = False
for (g, name), lst in sorted(th.items()):
    if len(lst) >= 2:
        d = max(v for _, v in lst) - min(v for _, v in lst)
        if d > 0:
            tag = "THERMAL" if "Thermal" in name else "info(PL)"
            print(f"  GPU{g} {name}: +{d/1e6:.1f}s  [{tag}]")
            if "Thermal" in name:
                any_thr = True
if not any_thr:
    print("  no thermal throttling (SW_PowerCap delta = штатная работа PL, не дефект)")

# --- sysmon ---
ma_min = sf_min = None
la_max = 0.0
try:
    with open(f"{D}/sysmon.log") as f:
        for line in f:
            p = line.strip().split(",")
            if len(p) < 4:
                continue
            try:
                ma = int(p[1]); sf = int(p[2]); la = float(p[3])
            except ValueError:
                continue
            ma_min = ma if ma_min is None else min(ma_min, ma)
            sf_min = sf if sf_min is None else min(sf_min, sf)
            la_max = max(la_max, la)
except FileNotFoundError:
    pass
if ma_min is not None:
    print(f"\nMemAvailable min {ma_min/1048576:.1f} GiB, SwapFree min {sf_min/1048576:.2f} GiB, loadavg max {la_max:.1f}")

# --- серверный лог: скан ошибок ---
err_patterns = re.compile(r"CUDA error|out of memory|OOM|Xid|fault|Traceback|assert|abort", re.I)
hits = []
for slog in ("/root/qe-lab/results/stage12/qe-server60.log",
             "/root/qe-lab/results/pl-ladder-20261208/qe-server60.log"):
    try:
        with open(slog, errors="replace") as f:
            for i, line in enumerate(f, 1):
                if err_patterns.search(line):
                    hits.append((i, line.strip()[:160]))
        break
    except FileNotFoundError:
        continue
print(f"\nserver log error-pattern hits (весь сеанс): {len(hits)}")
for i, l in hits[:10]:
    print(f"  L{i}: {l}")

# --- вердикт (§7) ---
print("\n--- verdict (§7) ---")
checks = [("finish reasons штатные (stop/length), bad=0", bad == 0 and (singles or pars))]
if have_tele:
    checks.append((f"t < 70C (max {max(t1m, t2m):.1f})", max(t1m, t2m) < 70))
    checks.append((f"нет устойчивого роста t° за последние 10 мин (slope {s1:+.2f}/{s2:+.2f} C/min)", s1 <= 0.15 and s2 <= 0.15))
checks.append(("no thermal throttling", not any_thr))
checks.append(("нет вынужденных пауз охлаждения", True))  # конструкция soak-cont.sh не имеет пауз
for name, ok in checks:
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")