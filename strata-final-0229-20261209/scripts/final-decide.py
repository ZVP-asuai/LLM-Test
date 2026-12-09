#!/usr/bin/env python3
# final-decide.py — выбор механизма генерации по правилу задания и запись config-final.json (копия конфигурации победителя).
# Правило: DFlash2 быстрее минимум на 5 % и качество не ухудшилось — остаётся DFlash2; MTP быстрее или разница меньше 5 % —
# остаётся MTP; экземпляры с ошибками в расчёт не идут. Скорость — медиана скорости генерации из журнала движка (tok/s)
# на трёх длинных генерациях (long1-long3, по 1000 токенов) всех корректно отработавших экземпляров варианта; качество —
# число верных ответов на три контрольных вопроса.
import glob, hashlib, json, os, shutil, statistics

F = "/var/lib/strata-data/final-20261209"
T = F + "/tests"
LONG = ("long1", "long2", "long3")
inst = []
for p in sorted(glob.glob(T + "/inst-*.json")):
    try:
        inst.append(json.load(open(p, encoding="utf-8")))
    except (OSError, ValueError) as e:
        print("skip %s: %s" % (p, e))


def tok(r):
    return r.get("tok_s") or r.get("decode_tok_s_api")


def pim(i):
    v = [tok(r) for r in (i.get("rows") or []) if r.get("cat") in LONG and tok(r)]
    return round(statistics.median(v), 2) if v else None


def mtp_loaded(i):
    """Слой MTP загружен, если движок написал об этом в стартовых строках ("strata mtp: draft layer loaded (... MiB of VRAM)")."""
    if i.get("interrupted_by_operator"):
        return False
    return bool((i.get("drafter_loaded") or {}).get("mtp_layer")) or any("draft layer loaded" in x for x in (i.get("startup_lines") or []))


res = {}
for label in sorted(set(i.get("cfg") for i in inst)):
    xs = [i for i in inst if i.get("cfg") == label]
    ok = [i for i in xs if i.get("ok")]
    rows = lambda group: [r for i in group for r in (i.get("rows") or [])]
    toks = [tok(r) for r in rows(ok) if r.get("cat") in LONG and tok(r)]
    q = [bool(r.get("ans_in_content") or r.get("ans_in_reasoning")) for r in rows(ok) if r.get("cat") == "quality"]
    res[label] = {
        "instances": [i.get("run") for i in xs], "ok_instances": [i.get("run") for i in ok],
        "failed_instances": {i.get("run"): (i.get("fail") or i.get("startup_bad") or i.get("engine_bad_lines") or "n_ok=%s" % i.get("n_ok"))
                            for i in xs if not i.get("ok")},
        "n_long": len(toks), "median_tok_s": round(statistics.median(toks), 2) if toks else None,
        "per_cat_median_tok_s": {c: (round(statistics.median([tok(r) for r in rows(ok) if r.get("cat") == c and tok(r)]), 2)
                                     if [r for r in rows(ok) if r.get("cat") == c and tok(r)] else None) for c in LONG},
        "per_instance_median_tok_s": {i["run"]: pim(i) for i in xs},
        "quality_ok": sum(q), "quality_n": len(q),
        "mtp_layer_loaded": [mtp_loaded(i) for i in ok],
        "max_temp_c": max([i.get("max", {}).get("temp", 0) for i in ok] or [0]),
        "max_vram_mib": [max([i.get("max", {}).get("vram", [0, 0])[g] for i in ok] or [0]) for g in (0, 1)],
        "draft_head_mib": [i.get("draft_head_mib") for i in ok],
    }

d, m = res.get("DF2") or {}, res.get("MTPR") or {}
if not d.get("ok_instances"):
    winner, why = "NONE", "no correct DFlash2 instance"
elif not m.get("ok_instances") or not any(m.get("mtp_layer_loaded") or [False]):
    winner, why = "DF2", "MTP has no correct instance with a loaded MTP layer: %s" % (m.get("failed_instances") or "not run")
else:
    ratio = d["median_tok_s"] / m["median_tok_s"]
    tag = "DFlash2 %.2f vs MTP %.2f tok/s (%+.1f%%), quality %d/%d vs %d/%d" % (
        d["median_tok_s"], m["median_tok_s"], (ratio - 1) * 100, d["quality_ok"], d["quality_n"], m["quality_ok"], m["quality_n"])
    if ratio >= 1.05 and d["quality_ok"] >= m["quality_ok"]:
        winner, why = "DF2", tag + " -> DFlash2 is at least 5% faster, quality not worse"
    elif ratio < 0.95:
        winner, why = "MTPR", tag + " -> MTP is faster"
    else:
        winner, why = "MTPR", tag + " -> the difference is below 5%"
if winner != "NONE":
    shutil.copyfile("%s/config-%s.json" % (F, winner.lower()), F + "/config-final.json")
    os.chmod(F + "/config-final.json", 0o644)
final_sha = hashlib.sha256(open(F + "/config-final.json", "rb").read()).hexdigest() if winner != "NONE" else None
out = {"winner": winner, "why": why, "config_final": F + "/config-final.json", "config_final_sha256": final_sha,
       "reps": {k: len(v.get("ok_instances") or []) for k, v in res.items()}, "variants": res}
json.dump(out, open(T + "/decision.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("DECISION winner=%s final_sha256=%s\n%s" % (winner, final_sha, why))
for k, v in res.items():
    print("%-5s ok=%s n_long=%s median=%s per_cat=%s per_inst=%s quality=%d/%d mtp_layer=%s max_temp=%s max_vram=%s" % (
        k, v["ok_instances"], v["n_long"], v["median_tok_s"], v["per_cat_median_tok_s"], v["per_instance_median_tok_s"],
        v["quality_ok"], v["quality_n"], v["mtp_layer_loaded"], v["max_temp_c"], v["max_vram_mib"]))
