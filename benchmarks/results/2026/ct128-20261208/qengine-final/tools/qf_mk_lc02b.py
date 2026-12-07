#!/usr/bin/env python3
"""qf_mk_lc02b.py — манифест v2 (ТЗ §6): lc02-fault-search с бюджетом 6144.

Создаёт tasks-<W>-lc02b.json из tasks-<W>.json для окон, где lc02 упирался в
max_tokens=3072. Результаты v2 не смешиваются с v1 (отдельные outdir и
manifest_version)."""
import json

for W in (65536, 262144, 524288):
    t = json.load(open("tasks-%d.json" % W, encoding="utf-8"))
    for task in t["tasks"]:
        if task["id"] == "lc02-fault-search":
            task["max_tokens"] = 6144
    t["manifest_version"] = "v2-lc02-6144"
    json.dump(t, open("tasks-%d-lc02b.json" % W, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("MK", W, "lc02.max_tokens=6144")
