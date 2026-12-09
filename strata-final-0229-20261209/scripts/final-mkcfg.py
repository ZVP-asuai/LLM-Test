#!/usr/bin/env python3
# final-mkcfg.py — собрать конфигурации финальной серии из действующего проверенного конфига прода CT128 (config-run-pin.json).
# Исходник не меняется. config-rollback.json / config-prev.json — байт-в-байт копия исходника (откат и контрольный экземпляр).
# config-df2.json — та же модель, те же args (включая CPU PIN и проверенные параметры DFlash2), но официальные Engine 0.1.73
# и Control 0.1.78, пакет драфтера — копия официального файла; config-mtp.json — то же с драфтером MTP (--draft mtp --spec 4,
# как собирает его Control: MTP_WINDOW), без параметров DFlash2 и без подбора окон prompt lookup.
# Аргумент 1 (через запятую) — переменные окружения из env исходника, которые официальное ядро знает (сверено по строкам
# бинарника); остальные — локальные патчи, в официальную конфигурацию не переносятся.
import copy, hashlib, json, os, sys

F = "/var/lib/strata-data/final-20261209"
SRC = "/var/lib/strata-data/strata-restored-20261208/config-run-pin.json"
ENG = F + "/engine/0.1.73-linux-x86_64-cuda-cuda13"
CTRL = F + "/terminal/0.1.78"
PACK = F + "/dflash2/qwen3.8-flash-next-dflash2.strata1.q4_0-selq4.pack"
VOCAB = F + "/dflash2/draft_vocab.bin"
DF_ONLY = ("--draft-model", "--draft-cap", "--draft-conf", "--draft-fallback", "--mtp-draft-vocab", "--lookup-max-t", "--lookup-sizes")
keep_env = set(x for x in (sys.argv[1] if len(sys.argv) > 1 else "").split(",") if x)


def drop(args, keys):
    out, skip = [], False
    for x in args:
        if skip:
            skip = False
            continue
        if x in keys:
            skip = True
            continue
        out.append(x)
    return out


def setarg(args, key, val):
    if key in args:
        args[args.index(key) + 1] = val
    else:
        args += [key, val]
    return args


def save(name, cfg):
    path = "%s/%s" % (F, name)
    json.dump(cfg, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    os.chmod(path, 0o644)
    print("%s sha256=%s" % (name, hashlib.sha256(open(path, "rb").read()).hexdigest()))


raw = open(SRC, "rb").read()
src = json.loads(raw.decode("utf-8"))
print("source sha256=%s keys=%s" % (hashlib.sha256(raw).hexdigest(), sorted(src)))
for name in ("config-rollback.json", "config-prev.json"):
    open("%s/%s" % (F, name), "wb").write(raw)
    os.chmod("%s/%s" % (F, name), 0o644)
    print("%s sha256=%s (byte copy)" % (name, hashlib.sha256(raw).hexdigest()))

base = copy.deepcopy(src)
base["exe"] = ENG + "/strata"
base["cwd"] = CTRL
base["lib_dirs"] = [ENG, "/opt/nvidia-host"]
env = base.get("env")
base["env"] = {k: v for k, v in env.items() if k in keep_env} if isinstance(env, dict) else {}
dropped = sorted(k for k in (env or {}) if k not in keep_env)
base["drafting"] = "manual"  # флаги драфтера передаются ровно как в args; Control их не переписывает
if isinstance(base.get("vision"), dict) and "exe" in base["vision"]:
    base["vision"]["exe"] = ENG + "/strata-vision"
setarg(base["args"], "--draft-model", PACK)
setarg(base["args"], "--mtp-draft-vocab", VOCAB)
if isinstance(base.get("user_args"), list):
    setarg(base["user_args"], "--draft-model", PACK)  # ручные параметры накладываются на args при каждом старте — путь тот же
base["host"], base["port"], base["log"] = "127.0.0.1", 8080, F + "/logs/engine.log"
save("config-df2.json", base)

mtp = copy.deepcopy(base)
mtp["args"] = drop(mtp["args"], DF_ONLY)
setarg(mtp["args"], "--draft", "mtp")
setarg(mtp["args"], "--spec", "4")
if isinstance(mtp.get("user_args"), list):  # иначе ручные параметры DFlash2 вернулись бы поверх args
    mtp["user_args"] = drop(mtp["user_args"], DF_ONLY)
    setarg(mtp["user_args"], "--spec", "4")
save("config-mtp.json", mtp)
print("env kept=%s dropped=%s" % (sorted(base["env"]), dropped))
print("DF2 args: " + " ".join(str(x) for x in base["args"]))
print("DF2 user_args: " + " ".join(str(x) for x in base.get("user_args") or []))
print("MTP args: " + " ".join(str(x) for x in mtp["args"]))
print("MTP user_args: " + " ".join(str(x) for x in mtp.get("user_args") or []))
left = [k for k, v in base.items() if isinstance(v, str) and ("strata-control-0.1.70" in v or "qwen-256k" in v)]
left += [k for k, v in (base.get("vision") or {}).items() if isinstance(v, str) and ("0.1.67" in v or "qwen-256k" in v)] if isinstance(base.get("vision"), dict) else []
print("keys still pointing at the old build: %s" % left)
