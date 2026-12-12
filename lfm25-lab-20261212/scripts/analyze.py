#!/usr/bin/env python3 -I
# analyze.py — сводка результатов: results.jsonl -> таблица + пики мониторинга.
# Использование: analyze.py <engine> [gpu-mon.csv]
import csv, glob, json, sys

engine = sys.argv[1]
mon = sys.argv[2] if len(sys.argv) > 2 else None
rows = [json.loads(l) for l in open("/opt/ct128-lab/logs/results.jsonl", encoding="utf-8")]
rows = [r for r in rows if r["engine"] == engine and r.get("result", {}).get("ok")]

print(f"engine={engine}")
print(f"{'test':4} {'run':>3} {'prompt_n':>8} {'gen_n':>5} {'TTFT,s':>8} {'wall,s':>8} {'prefill t/s':>11} {'decode t/s':>10}")
best = {}
for r in rows:
    res = r["result"]; t = timings = res.get("timings") or {}
    pn, gn = res.get("prompt_n") or t.get("prompt_n"), res.get("gen_n") or t.get("predicted_n")
    ttft = res.get("ttft_s") or (t.get("prompt_ms", 0) / 1000 if t.get("prompt_ms") else None)
    wall = res.get("wall_s")
    prefill = t.get("prompt_per_second") or ((pn / (ttft or 1)) if pn and ttft else None)
    decode = t.get("predicted_per_second") or ((gn / (wall - ttft) if wall and ttft and gn else None))
    print(f"{r['test']:4} {r['run']:>3} {pn or '-':>8} {gn or '-':>5} "
          f"{round(ttft,2) if ttft else '-':>8} {round(wall,2):>8} "
          f"{round(prefill) if prefill else '-':>11} {round(decode) if decode else '-':>10}")
    if r["run"] > 0:  # измерительные прогоны
        b = best.setdefault(r["test"], {})
        if ttft: b["ttft"] = max(b.get("ttft", 0), ttft)
        if prefill: b["prefill"] = max(b.get("prefill", 0), prefill)
        if decode: b["decode"] = max(b.get("decode", 0), decode)
print("\nЛУЧШИЕ (измерительные прогоны):")
for k, v in sorted(best.items()):
    print(f"  {k}: TTFT={round(v.get('ttft',0),2)}s prefill={round(v.get('prefill',0))} t/s decode={round(v.get('decode',0))} t/s")

if mon and glob.glob(mon):
    peak_t = peak_p = peak_v = 0
    for line in list(csv.reader(open(sorted(glob.glob(mon))[-1])))[1:]:
        if len(line) >= 5:
            try:
                peak_t = max(peak_t, float(line[1])); peak_p = max(peak_p, float(line[2])); peak_v = max(peak_v, float(line[4]))
            except ValueError: pass
    print(f"\nПики мониторинга ({sorted(glob.glob(mon))[-1]}): temp={peak_t:.0f}C power={peak_p:.0f}W vram={peak_v/1024:.2f}GiB")
