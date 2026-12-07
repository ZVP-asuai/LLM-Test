#!/usr/bin/env python3
"""qf_fixcfg.py — ретро-пересчёт config_check из server.log (исправленный
config_problems: env берётся из start-строки / env-строки лога).
PATTERN — глоб для директорий результатов (по умолчанию results-lc02b-*).
invalid_config -> ok, только если проблем реально нет."""
import glob
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lcrx", os.path.join(HERE, "lc-runner.py"))
lcr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lcr)

pat = sys.argv[1] if len(sys.argv) > 1 else "results-lc02b-*"
engines = {e["id"]: e for e in
           json.load(open("/root/qefinal/engines.json", encoding="utf-8"))["engines"]}
for eng_file in ("engines-174.json",):
    p = os.path.join("/root/qefinal", eng_file)
    if os.path.exists(p):
        engines.update({e["id"]: e for e in
                        json.load(open(p, encoding="utf-8"))["engines"]})
KW = ("context:", "kv pool", "reasoning effort probe", "vision", "drafter",
      "max-ctx", "max ctx", "kv bits", "4-bit", "fp8", "env:")
for rp in sorted(glob.glob("/root/qefinal/%s/*/run.json" % pat)):
    r = json.load(open(rp, encoding="utf-8"))
    slog = os.path.join(os.path.dirname(rp), "server.log")
    if not os.path.exists(slog):
        print("SKIP no server.log:", rp)
        continue
    evi = [ln[:300] for ln in open(slog, encoding="utf-8", errors="replace")
           if any(k in ln.lower() for k in KW)][-30:]
    probs = lcr.config_problems(evi, engines.get(r.get("engine_id"), {}))
    old = r.get("status")
    if not probs and old == "invalid_config":
        r["status"] = "ok"
    r["config_check"] = probs
    json.dump(r, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("%s %s: %s->%s %s" % ("FIXED" if r["status"] != old else "KEEP",
                                rp.split("qefinal/")[1], old, r["status"],
                                probs or "OK"))
