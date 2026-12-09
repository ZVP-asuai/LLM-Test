#!/usr/bin/env python3
# f-mtpr.py — конфигурация настоящего варианта MTP (config-mtpr.json) из config-mtp.json: то же самое плюс --mtp DIR.
# Официальный движок без --mtp DIR слой MTP не грузит ("+0 MiB for the draft head", остаётся только prompt lookup).
# DIR — готовый слой MTP в штатном формате движка (experts.bin + experts.txt + dense.bin + dense.txt), собранный 01.12.2026
# штатным tools/mtp_rt.py Control из mtp-q4_0.gguf; ничего не скачивается и не пересобирается.
import hashlib, json

F = "/var/lib/strata-data/final-20261209"
MTPDIR = "/var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/rt-q4_0"
c = json.load(open(F + "/config-mtp.json", encoding="utf-8"))
a = [str(x) for x in c["args"]]
if "--mtp" in a:
    a[a.index("--mtp") + 1] = MTPDIR
else:
    a += ["--mtp", MTPDIR]
c["args"] = a
raw = json.dumps(c, indent=1, ensure_ascii=False).encode("utf-8")
open(F + "/config-mtpr.json", "wb").write(raw)
print("config-mtpr.json sha256=%s" % hashlib.sha256(raw).hexdigest())
print("args: " + " ".join(a))
print("user_args: " + " ".join(str(x) for x in c.get("user_args") or []))
print("drafting=%r cwd=%s exe=%s" % (c.get("drafting"), c["cwd"], c["exe"]))
