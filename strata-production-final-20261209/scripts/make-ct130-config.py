#!/usr/bin/env python3
# make-ct130-config.py — конфигурация для CT130 (config-ct130.json) из финальной конфигурации CT128 (config-final.json).
# Меняются только пути и адрес прослушивания; модель, квантование, движок, CPU PIN, распределение по картам, контекст,
# механизм генерации и параметры — те же. Ничего из существующего в CT130 не используется и не перезаписывается: все
# компоненты лежат внутри /var/lib/strata-data/final-20261209, модель — в хранилище (в CT130 оно смонтировано как
# /mnt/models-store, в CT128 — /mnt/models, символическая ссылка на тот же каталог).
# usage: make-ct130-config.py [финальный конфиг] [куда записать]
import hashlib, json, os, sys

F = "/var/lib/strata-data/final-20261209"
SRC = sys.argv[1] if len(sys.argv) > 1 else F + "/config-final.json"
DST = sys.argv[2] if len(sys.argv) > 2 else F + "/config-ct130.json"
REPL = [("/var/lib/strata-data/ct128-lab-20261201/mtp-qwen38/rt-q4_0", F + "/mtp/rt-q4_0"),
        ("/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06", F + "/pack/unsloth-ud-q4_k_xl-ablm06"),
        ("/var/lib/strata-data/expert-profile.bin", F + "/expert-profile.bin"),
        ("/mnt/models/Qwen 3.8V Flash Next/", "/mnt/models-store/Qwen 3.8V Flash Next/")]
changed = []


def walk(x, where):
    if isinstance(x, dict):
        return {k: walk(v, where + "." + str(k)) for k, v in x.items()}
    if isinstance(x, list):
        return [walk(v, where + "[%d]" % i) for i, v in enumerate(x)]
    if isinstance(x, str):
        y = x
        for a, b in REPL:
            if a in y:
                y = y.replace(a, b)
        if y != x:
            changed.append((where, x, y))
        return y
    return x


cfg = json.load(open(SRC, encoding="utf-8"))
out = walk(cfg, "cfg")
out["host"], out["port"], out["log"] = "0.0.0.0", 8080, F + "/logs/engine-ct130.log"
out["no_key"] = False  # в CT130 сервис доступен из локальной сети — только с ключом API из /etc/strata/strata.env
raw = json.dumps(out, indent=1, ensure_ascii=False).encode("utf-8")
open(DST, "wb").write(raw)
os.chmod(DST, 0o644)
print("source %s sha256=%s" % (SRC, hashlib.sha256(open(SRC, "rb").read()).hexdigest()))
print("%s sha256=%s" % (DST, hashlib.sha256(raw).hexdigest()))
for w, a, b in changed:
    print("  %s: %s -> %s" % (w, a, b))
print("host=%s port=%s no_key=%s" % (out["host"], out["port"], out.get("no_key")))
