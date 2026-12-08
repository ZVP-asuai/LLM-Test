#!/usr/bin/env python3
# soak-cont-analyze.py v3 (2026-12-08) — анализ непрерывного soak §7.
# Исправления по указанию владельца 2026-12-08 (п.3-4):
#  1) скан ошибок серверного лога: строгие паттерны реальных CUDA/OOM/Xid/Traceback/CUBLAS-сбоев с
#     границами слов; benign-счётчик "0 instantiate OOM" (статистика expert cache) — в whitelist;
#     временные границы: если в каталоге soak есть serverlog-offset.txt (записан на старте забегa),
#     сканируются только строки ПОСЛЕ offset; иначе — весь сеанс с явной пометкой (для старых забегов);
#  2) НЕТ телеметрии в окне = FAIL (раньше: молчаливый пропуск = фактически PASS);
#  3) зоны t° §4 явно: <65 предпочтительно / 65-68 допустимо / >=68 WARNING / >=70 FAIL hard stop;
#  4) тренд последних 10 мин + throttle-дельты (в FAIL только thermal; powercap — штатная работа PL);
#  5) проверка искусственных пауз: макс. промежуток между завершениями итераций (soak.log);
#  6) run-tag: файлы probes{TAG}.jsonl / soak{TAG}.log / sysmon{TAG}.log / throttle{TAG}.csv.
# Запуск: python3 soak-cont-analyze.py [dir] [run_tag] [telemetry_csv]
import json, re, sys
from collections import defaultdict
from datetime import datetime

D = sys.argv[1] if len(sys.argv) > 1 else "/root/qe-lab/results/soak-cont-20261208"
TAG = sys.argv[2] if len(sys.argv) > 2 else ""
SD = "/root/qe-lab/results/pl-ladder-20261208"
TELE = sys.argv[3] if len(sys.argv) > 3 else f"{SD}/telemetry2.csv"
ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}")

def iso2ts(s):
    return datetime.fromisoformat(s).timestamp()

# --- окно soak (ISO-метка в любом месте строки) ---
start = end = None
try:
    with open(f"{D}/soak{TAG}.log") as f:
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
    print("ВНИМАНИЕ: SOAKCONT_START не найден — окно определяется по записям пробов")
    start = 0
if end is None:
    end = datetime.now().timestamp()

# --- записи: single (есть ts) и par2-агрегаты (records[] + aggregate_*) ---
singles, pars = [], []
bad = 0
fin = defaultdict(int)
with open(f"{D}/probes{TAG}.jsonl") as f:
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

# --- проверка искусственных пауз: промежутки между завершениями итераций ---
max_gap = 0.0
gap_at = None
prev_ts = None
try:
    with open(f"{D}/soak{TAG}.log") as f:
        for line in f:
            m = ISO.match(line)
            if m and " iter=" in line:
                ts = iso2ts(m.group(0))
                if prev_ts is not None and ts - prev_ts > max_gap:
                    max_gap = ts - prev_ts
                    gap_at = line.strip()[:80]
                prev_ts = ts
except FileNotFoundError:
    pass
print(f"\nпаузы: макс. промежуток между итерациями {max_gap:.0f}s (включает длительность самого пробa;")
print(f"       конструктивно soak-cont.sh не имеет sleep/cooldown; порог подозрения 240s)")

# --- телеметрия в окне + тренд последних 10 мин ---
rows = []
try:
    with open(TELE) as f:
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
have_tele = bool(win)
if have_tele:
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

# --- зоны t° §4 ---
def temp_zone(t):
    if t is None:
        return "NO-TELEMETRY"
    if t >= 70:
        return "FAIL(>=70 hard stop §4)"
    if t >= 68:
        return "WARNING(>=68 §4: продолжить, снизить PL после забега)"
    if t >= 65:
        return "acceptable(65-68 §4)"
    return "OK(<65 preferred §4)"
if have_tele:
    print(f"зоны t°: GPU0 {temp_zone(t1m)} | GPU1 {temp_zone(t2m)}")

# --- throttle deltas ---
th = defaultdict(list)
try:
    with open(f"{D}/throttle{TAG}.csv") as f:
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
    with open(f"{D}/sysmon{TAG}.log") as f:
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

# --- серверный лог: строгий скан реальных ошибок + временные границы ---
ERR = re.compile(
    r"CUDA error|CUDA out of memory|out of memory|OOM killer|oom-kill|\bXid\b|Traceback|"
    r"illegal memory access|illegal address|uncorrectable|RuntimeError|segmentation fault|"
    r"SIGABRT|core dumped|assertion failed|CUBLAS_STATUS_(?!SUCCESS)", re.I)
# CUBLAS_STATUS_(?!SUCCESS) в re без PCRE не работает -> отдельная проверка ниже
BENIGN = re.compile(r"\b0 instantiate OOM\b")
offset = None
offset_path = None
try:
    with open(f"{D}/serverlog-offset.txt") as f:
        lines = [x.strip() for x in f if x.strip()]
        if lines:
            offset_path = lines[0]
        if len(lines) >= 2:
            offset = int(lines[1])
except FileNotFoundError:
    pass
slog = None
for cand in (offset_path, "/root/qe-lab/results/stage12/qe-server60.log",
             "/root/qe-lab/results/pl-ladder-20261208/qe-server60.log"):
    if cand:
        try:
            open(cand, errors="replace").close()
            slog = cand
            break
        except FileNotFoundError:
            continue
hits = []
scan_note = "весь сеанс (offset не записан — старый забег; строки без временных меток)"
if slog:
    with open(slog, errors="replace") as f:
        for i, line in enumerate(f, 1):
            if offset is not None and i <= offset:
                continue
            if BENIGN.search(line):
                continue  # benign-счётчик expert cache "0 instantiate OOM"
            if ERR.search(line):
                hits.append((i, line.strip()[:160]))
    if offset is not None:
        scan_note = f"окно забега: строки > {offset} (offset записан на старте)"
    # CUBLAS со сбоем: отдельная проверка (без lookahead)
    with open(slog, errors="replace") as f:
        for i, line in enumerate(f, 1):
            if offset is not None and i <= offset:
                continue
            if re.search(r"CUBLAS_STATUS", line) and not re.search(r"CUBLAS_STATUS_SUCCESS", line):
                hits.append((i, line.strip()[:160]))
print(f"\nсерверный лог ({slog or 'не найден'}): скан [{scan_note}]")
print(f"реальных ошибок (CUDA/OOM/Xid/Traceback/CUBLAS/segfault): {len(hits)}")
for i, l in hits[:10]:
    print(f"  L{i}: {l}")
n_real_err = len(hits)

# --- вердикт (§7) ---
print("\n--- verdict (§7, v3) ---")
checks = [("finish reasons штатные (stop/length), bad=0", bad == 0 and (singles or pars))]
if have_tele:
    checks.append((f"телеметрия в окне: n={len(win)}", True))
    checks.append((f"t < 70C (max {max(t1m, t2m):.1f})", max(t1m, t2m) < 70))
    checks.append((f"нет устойчивого роста t° за последние 10 мин (slope {s1:+.2f}/{s2:+.2f} C/min)", s1 <= 0.15 and s2 <= 0.15))
else:
    checks.append(("телеметрия в окне присутствует (нет телеметрии = FAIL)", False))
checks.append(("no thermal throttling", not any_thr))
checks.append((f"нет искусственных пауз (макс. gap {max_gap:.0f}s <= 240s; конструкция без sleep)", max_gap <= 240))
checks.append((f"серверный лог: 0 реальных CUDA/OOM/Xid/Traceback ошибок ({scan_note})", n_real_err == 0))
warn68 = have_tele and max(t1m, t2m) >= 68
for name, ok in checks:
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
if warn68:
    print(f"  [WARNING §4] max t° {max(t1m, t2m):.1f} >= 68: зона предупреждения — продолжить забег можно,")
    print("               но для production снизить PL / улучшить обдув (решение владельца; пауз охлаждения нет)")
verdict = all(ok for _, ok in checks)
print(f"\nИТОГ: {'PASS' if verdict else 'FAIL'}")