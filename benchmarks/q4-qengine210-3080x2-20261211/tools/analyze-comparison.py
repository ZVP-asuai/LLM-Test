#!/usr/bin/env python3
"""analyze-comparison.py — сводная таблица сравнения конфигураций из runs.jsonl.

Использование: python3 -I analyze-comparison.py <runs.jsonl> [<runs.jsonl> ...]
Фильтр: kind=="measured", ok==true. Группировка: (engine, pl, ctx) -> медианы
prefill_tps / decode_tps / ttft_s / energy_net_j / temp_max. Вывод: markdown-таблицы.
Методика та же, что в q4_report.py (10.12): медиана действительных прогонов.
"""
import json
import statistics
import sys
from collections import defaultdict


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def fmt(v, nd=1):
    return ("%.*f" % (nd, v)) if v is not None else "—"


def main(paths):
    groups = defaultdict(list)
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("kind") != "measured" or not r.get("ok"):
                    continue
                key = (r.get("engine"), r.get("pl"), r.get("ctx"), r.get("sweep"))
                groups[key].append(r)

    print("| Движок | PL, Вт | Sweep | ctx | N | Prefill, т/с | Decode, т/с | TTFT, с | Энергия, кДж | T max, °C |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for (eng, pl, ctx, sweep), rs in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), kv[0][1] or 0, kv[0][2] or 0, str(kv[0][3]))):
        pre = med([r.get("prefill_tps") for r in rs])
        dec = med([r.get("decode_tps") for r in rs])
        ttft = med([r.get("ttft_s") for r in rs])
        en = med([r.get("energy_net_j") or r.get("energy_j") for r in rs])
        tmax = max((r.get("temp_max") or 0) for r in rs)
        print("| %s | %s | %s | %s | %d | %s | %s | %s | %s | %s |" % (
            eng, fmt(pl, 0), sweep, ctx, len(rs),
            fmt(pre, 0), fmt(dec, 1), fmt(ttft, 1), fmt((en or 0) / 1000, 2), fmt(tmax, 1)))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1:])