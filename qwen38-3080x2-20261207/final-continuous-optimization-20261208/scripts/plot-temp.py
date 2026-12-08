#!/usr/bin/env python3
# plot-temp.py <telemetry2.csv> <out.png> [phases.log] [soak_start_ts soak_end_ts]
# Графики t°/power/fan по обеим картам с маркерами уровней PL (§11 «температурные графики»).
import sys, re
from datetime import datetime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

csv_path, out = sys.argv[1], sys.argv[2]
markers = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != "-" else None
soak_w = (float(sys.argv[4]), float(sys.argv[5])) if len(sys.argv) > 5 else None

ts, t1, p1, f1, t2, p2, f2 = [], [], [], [], [], [], []
with open(csv_path) as fh:
    next(fh)
    for line in fh:
        p = line.strip().split(",")
        if len(p) < 17:
            continue
        try:
            ts.append(datetime.fromtimestamp(float(p[0])))
            t1.append(float(p[1])); p1.append(float(p[2])); f1.append(float(p[7]))
            t2.append(float(p[9])); p2.append(float(p[10])); f2.append(float(p[15]))
        except ValueError:
            continue

fig, axes = plt.subplots(3, 1, figsize=(13, 9), sharex=True)
fig.suptitle("CT128 2xRTX3080 — continuous session telemetry (2s sampling)")
axes[0].plot(ts, t1, label="GPU0 temp", lw=0.9)
axes[0].plot(ts, t2, label="GPU1 temp", lw=0.9)
axes[0].axhline(68, color="orange", ls="--", lw=0.8, label="68C warning")
axes[0].axhline(70, color="red", ls="--", lw=0.8, label="70C hard limit")
axes[0].set_ylabel("Temp, C")
axes[0].legend(loc="upper left", fontsize=8)
axes[0].set_title("GPU core temp (hotspot/mem-junction sensors not exposed on this platform)")

axes[1].plot(ts, p1, label="GPU0 power", lw=0.9)
axes[1].plot(ts, p2, label="GPU1 power", lw=0.9)
axes[1].set_ylabel("Power, W")
axes[1].legend(loc="upper left", fontsize=8)

axes[2].plot(ts, f1, label="GPU0 fan", lw=0.9)
axes[2].plot(ts, f2, label="GPU1 fan", lw=0.9)
axes[2].set_ylabel("Fan, %")
axes[2].legend(loc="upper left", fontsize=8)
axes[2].set_xlabel("time")

if markers:
    try:
        with open(markers) as fh:
            for line in fh:
                m = re.match(r"(\S+) PL_SET (\d+)W", line)
                if m:
                    x = datetime.fromisoformat(m.group(1))
                    for ax in axes:
                        ax.axvline(x, color="gray", ls=":", lw=0.6)
                    axes[0].annotate(f"{m.group(2)}W", (x, axes[0].get_ylim()[1]),
                                     fontsize=7, ha="center", va="bottom", color="gray")
    except FileNotFoundError:
        pass
if soak_w:
    for ax in axes:
        ax.axvspan(datetime.fromtimestamp(soak_w[0]), datetime.fromtimestamp(soak_w[1]),
                   color="green", alpha=0.08)

fig.autofmt_xdate()
fig.tight_layout()
fig.savefig(out, dpi=110)
print(f"PLOT_SAVED {out} points={len(ts)}")