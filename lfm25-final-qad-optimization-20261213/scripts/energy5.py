#!/usr/bin/env python3
# energy5.py — ТЗ №5: энергозатраты по фазам из thermal.csv (интервал 2 с).
import csv
from collections import OrderedDict

ph = OrderedDict()
for r in csv.DictReader(open("/opt/ct128-lab/tz5/thermal.csv")):
    p = r.get("phase")
    if not p:
        continue
    d = ph.setdefault(p, {"n": 0, "pw": 0.0, "tmax": 0.0})
    d["n"] += 1
    try:
        d["pw"] += float(r.get("power_w") or 0)
    except Exception:
        pass
    try:
        d["tmax"] = max(d["tmax"], float(r.get("temp_gpu_c") or 0))
    except Exception:
        pass

for p, d in ph.items():
    dur = d["n"] * 2
    avg = d["pw"] / d["n"] if d["n"] else 0
    wh = d["pw"] * 2 / 3600.0
    print(f"{p:16s} dur={dur:5d}s avg_W={avg:6.1f} Wh={wh:6.2f} Tmax={d['tmax']:5.1f}")
