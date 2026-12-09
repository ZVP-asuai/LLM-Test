#!/usr/bin/env python3
# final-endstate.py — конечное состояние CT128 после финальной проверки (вызывается цепочкой один раз).
# Все критерии финального юнита выполнены -> юнит strata-final включается и запускается (модель грузится при старте).
# Иначе юнит отключается и прод возвращается прежним скриптом c5-arm-restore.sh (прежний проверенный конфиг).
import json, os, subprocess, time

F = "/var/lib/strata-data/final-20261209"
T = F + "/tests"


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


def load(name, default):
    try:
        return json.load(open("%s/%s" % (T, name), encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("missing %s: %s" % (name, e))
        return default


n, s = load("final.json", {}), load("soak-final.json", {})
result, status = sh("systemctl show -p Result --value strata-final"), sh("systemctl show -p ExecMainStatus --value strata-final")


def needle_by_task(n):
    """Критерии задания для 256K: промпт 240–250K токенов, извлечение из начала, середины и конца (3 из 3), генерация не меньше
    500 токенов, без ошибок. Дополнительно заданная скриптом сумма трёх чисел — отдельная строка: в первом запуске ответ
    оборван самим лимитом 1200 токенов до раздела с суммой (модель процитировала длинные куски текста вокруг заметок)."""
    return bool(n) and n.get("in_range") is True and n.get("codes_n") == "3/3" and n.get("gen_ge_500") is True and not n.get("error")


crit = {"needle_256k_by_task": needle_by_task(n),
        "soak_15min": s.get("verdict") == "PASS" and (s.get("minutes") or 0) >= 15,
        "temp_le_70": bool(s.get("temp_le_70")),
        "clean_stop": result == "success" and status in ("0", "")}
info = {"needle_strict_with_sum": n.get("verdict") == "PASS", "soak_verdict": s.get("verdict")}
json.dump({"criteria": crit, "informational": info, "unit_result_after_stop": result, "exec_main_status": status},
          open(T + "/stage3.done", "w"), indent=1)
print("CRITERIA %s info=%s result=%s status=%s" % (crit, info, result, status))
if all(crit.values()):
    subprocess.call(["systemctl", "enable", "strata-final"])
    t = time.time()
    rc = subprocess.call(["systemctl", "start", "strata-final"])
    print("FINAL_STATE final-unit rc=%s start_s=%.1f active=%s enabled=%s vram=%s" % (
        rc, time.time() - t, sh("systemctl is-active strata-final"), sh("systemctl is-enabled strata-final"),
        sh("nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr '\\n' ' '")))
else:
    subprocess.call(["systemctl", "disable", "strata-final"])
    with open(T + "/endstate-restore.log", "w") as f:
        rc = subprocess.call(["bash", "/root/strata-research-20261208/c5-arm-restore.sh", "config-run-pin.json"], stdout=f, stderr=subprocess.STDOUT)
    print("FINAL_STATE previous-prod-restore rc=%s active=%s failed_criteria=%s" % (
        rc, sh("systemctl is-active strata-restored"), [k for k, v in crit.items() if not v]))
