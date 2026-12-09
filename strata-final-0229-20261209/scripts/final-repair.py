#!/usr/bin/env python3
# final-repair.py — восстановить итоговые файлы экземпляров (inst-<run>.json), у которых контроллер собрал все данные,
# но остановился с ошибкой на итоговой обработке (неверные регулярные выражения в первой правке final-run.py; исправлено
# в 19:26, поздние серии шли уже по исправленному контроллеру). Данные запросов и журналы движка не меняются: строки движка
# дописываются в записи запросов той же функцией reconcile, что и в контроллере; максимум температуры и питания — из
# посекундной телеметрии сборщика, VRAM — из замеров перед запросами.
# usage: final-repair.py a-1-DF2=DF2 p-1-PREV=PREV
import importlib.util, json, re, sys

F = "/var/lib/strata-data/final-20261209"
spec = importlib.util.spec_from_file_location("fr", F + "/bin/final-run.py")
fr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fr)
lib, DD = fr.lib, fr.DD

for item in sys.argv[1:]:
    run, label = item.split("=")
    elog, req, slog = "%s/engine-%s.log" % (DD, run), "%s/req-%s.jsonl" % (DD, run), "%s/server-%s.log" % (DD, run)
    etext = open(elog, errors="replace").read()
    stext = open(slog, errors="replace").read()
    lines = etext.splitlines()[:400]
    info = {"run": run, "cfg": label, "repaired": True, "sha_cfg": fr.sha_file(fr.cfg_of(label)),
            "engine_cmd": lines[0][:3000] if lines else None}
    info["startup_got"] = lib.startup(etext)
    info["startup_lines"] = [x[:300] for x in lines if re.search(
        r"draft|MTP|pool workers|aux cpus|layer split|expert cache|VRAM free|prompt chunk|PCIe share|version|kv|split", x, re.I)][:60]
    d = str(info["startup_got"].get("draft", ""))
    head = re.search(r"\(\+(\d+) MiB for the draft head", etext)
    info["draft_head_mib"] = int(head.group(1)) if head else None
    info["drafter_lines"] = [x[:400] for x in lines if re.search(r"dflash2 drafter on|strata dflash2|draft head|\bMTP\b", x)][:14]
    df2 = "DFlash2 drafter on" in d or any("DFlash2 drafter on" in x for x in info["drafter_lines"])
    mtp_on = (info["draft_head_mib"] or 0) > 0
    bad = []
    if label == "DF2" and not df2:
        bad.append("no DFlash2 drafter line")
    if label == "MTPR" and not mtp_on:
        bad.append("MTP layer not loaded (draft head +0 MiB)")
    if label in ("MTPR", "MTP") and df2:
        bad.append("DFlash2 is loaded in the MTP variant")
    if not info["startup_got"].get("workers"):
        bad.append("no workers line")
    info["drafter_loaded"] = {"dflash2": df2, "mtp_layer": mtp_on}
    info["startup_bad"] = bad
    info["reconciled"] = fr.reconcile(req, elog)
    rows = [json.loads(x) for x in open(req, encoding="utf-8")]
    info["rows"] = rows
    info["n_ok"] = sum(1 for r in rows if r.get("completion_tokens") and not r.get("error"))
    info["engine_bad_lines"] = [x[:300] for x in etext.splitlines() if lib.RE_BAD.search(x)][:20]
    sam = [x for x in (json.loads(l) for l in open("%s/lab-%s.jsonl" % (DD, run)) if l.strip()) if "gpu" in x]
    # строка телеметрии: index, util.gpu, util.mem, power.draw, temperature.gpu, clocks.graphics, clocks.memory, throttle, memory.used
    info["max"] = {"temp": max(g[4] for x in sam for g in x["gpu"]),
                   "power": [max(g[3] for x in sam for g in x["gpu"] if int(g[0]) == i) for i in (0, 1)],
                   "vram": [max(g[8] for x in sam for g in x["gpu"] if int(g[0]) == i) for i in (0, 1)],
                   "rss_mib": None, "cg_mib": max(x.get("cg", {}).get("mem_mb", 0) for x in sam)}
    info["stopped_cleanly"] = "[strata] stopped" in stext[-400:]
    info["stop_s"] = None  # замер времени остановки не сохранился (контроллер упал после него)
    info["ok"] = (len(rows) == 8 and info["n_ok"] == 8 and not info["engine_bad_lines"] and info["stopped_cleanly"])
    json.dump(info, open("%s/inst-%s.json" % (DD, run), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("REPAIR %s cfg=%s ok=%s n_ok=%s reconciled=%s startup_bad=%s head=%s max=%s" % (
        run, label, info["ok"], info["n_ok"], info["reconciled"], bad, info["draft_head_mib"], json.dumps(info["max"])))
