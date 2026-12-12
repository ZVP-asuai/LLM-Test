#!/usr/bin/env python3 -I
# analyze.py v2 — сводка результатов: results.jsonl -> таблица + пики мониторинга.
# v2 (ТЗ№2): поддержка поля "cfg" (группировка по конфигам) и чтение мон-CSV v2
# с РАЗДЕЛЬНЫМИ колонками по заголовку (ts,temp_gpu_c,temp_hotspot_c,temp_memory_c,
# power_w,util_pct,vram_used_mb,rss_server_mb,clocks_sm_mhz).
# Использование: analyze.py <engine> [cfg|*] [gpu-mon*.csv]
import csv, glob, json, sys

engine = sys.argv[1]
cfg = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "*" else None
monpat = sys.argv[3] if len(sys.argv) > 3 else None
rows = [json.loads(l) for l in open("/opt/ct128-lab/logs/results.jsonl", encoding="utf-8")]
rows = [r for r in rows if r["engine"] == engine and r.get("result", {}).get("ok")
        and (cfg is None or r.get("cfg", "base") == cfg)]

print(f"engine={engine}" + (f" cfg={cfg}" if cfg else " (все cfg)"))
print(f"{'cfg':14} {'test':4} {'run':>3} {'prompt_n':>8} {'gen_n':>5} {'TTFT,s':>8} {'wall,s':>8} {'prefill t/s':>11} {'decode t/s':>10}")
best = {}
for r in rows:
    res = r["result"]; t = timings = res.get("timings") or {}
    pn, gn = res.get("prompt_n") or t.get("prompt_n"), res.get("gen_n") or t.get("predicted_n")
    ttft = res.get("ttft_s") or (t.get("prompt_ms", 0) / 1000 if t.get("prompt_ms") else None)
    wall = res.get("wall_s")
    prefill = t.get("prompt_per_second") or ((pn / (ttft or 1)) if pn and ttft else None)
    decode = t.get("predicted_per_second") or ((gn / (wall - ttft) if wall and ttft and gn else None))
    c = r.get("cfg", "base")
    print(f"{c:14} {r['test']:4} {r['run']:>3} {pn or '-':>8} {gn or '-':>5} "
          f"{round(ttft,2) if ttft else '-':>8} {round(wall,2):>8} "
          f"{round(prefill) if prefill else '-':>11} {round(decode) if decode else '-':>10}")
    if r["run"] > 0:  # измерительные прогоны
        b = best.setdefault((c, r["test"]), {})
        if ttft: b["ttft"] = max(b.get("ttft", 0), ttft)
        if prefill: b["prefill"] = max(b.get("prefill", 0), prefill)
        if decode: b["decode"] = max(b.get("decode", 0), decode)
print("\nЛУЧШИЕ (измерительные прогоны, по cfg/тест):")
for (c, k), v in sorted(best.items()):
    print(f"  {c:14} {k}: TTFT={round(v.get('ttft',0),2)}s prefill={round(v.get('prefill',0))} t/s decode={round(v.get('decode',0))} t/s")

if monpat and glob.glob(monpat):
    path = sorted(glob.glob(monpat))[-1]
    rdr = list(csv.reader(open(path, encoding="utf-8")))
    if not rdr:
        print(f"\nмониторинг {path}: пустой")
        sys.exit(0)
    hdr = rdr[0]
    idx = {name: i for i, name in enumerate(hdr)}
    def fnum(v):
        try: return float(v)
        except Exception: return None
    peaks, rss_peak = {}, 0
    for line in rdr[1:]:
        for col in ("temp_gpu_c", "temp_hotspot_c", "temp_memory_c", "power_w", "vram_used_mb", "clocks_sm_mhz"):
            if col in idx and len(line) > idx[col]:
                v = fnum(line[idx[col]])
                if v is not None:
                    peaks[col] = max(peaks.get(col, 0.0), v)
        if "rss_server_mb" in idx and len(line) > idx["rss_server_mb"]:
            v = fnum(line[idx["rss_server_mb"]])
            if v is not None: rss_peak = max(rss_peak, v)
    print(f"\nПики мониторинга ({path}):")
    print(f"  temp_gpu={peaks.get('temp_gpu_c',0):.0f}C hotspot={peaks.get('temp_hotspot_c',0):.0f}C "
          f"mem={peaks.get('temp_memory_c',0):.0f}C power={peaks.get('power_w',0):.0f}W "
          f"vram={peaks.get('vram_used_mb',0)/1024:.2f}GiB sm={peaks.get('clocks_sm_mhz',0):.0f}MHz rss_peak={rss_peak:.0f}MiB")
