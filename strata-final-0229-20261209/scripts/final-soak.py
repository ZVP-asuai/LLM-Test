#!/usr/bin/env python3
# final-soak.py — проверка последовательными запросами (CT128, финальный юнит): заданное число минут без пауз идут
# короткий запрос, длинная генерация и промпт 8K; перед каждым фиксируются VRAM, температура, питание, RSS процессов
# экземпляра и память его cgroup, состав процессов (перезапусков нет) и ответ /health.
# Итог: медианы скорости в первой и последней трети каждой категории, рост памяти, максимум температуры, ошибки.
# usage: final-soak.py --port 8080 --unit strata-final --minutes 15 --out <каталог> --tag T
import argparse, importlib.util, json, os, re, statistics, time

F = "/var/lib/strata-data/final-20261209"
spec = importlib.util.spec_from_file_location("lib", F + "/bin/final-lib.py")
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)
P_8K = "/root/qe-lab/prompts/fill_8k.txt"
Q_SHORT = "Объясни простыми словами, что такое эксперт-кэш в MoE-моделях. Приведи один конкретный пример из практики."
L2 = ("Напиши развёрнутое руководство из 15 разделов для начинающего электромонтажника шкафов автоматики: "
      "в каждом разделе 4–6 предложений и один практический совет. Без введения и заключения.")


def procs(unit):
    """(список pid экземпляра, сумма RSS МиБ, память cgroup МиБ)."""
    cg = "/sys/fs/cgroup" + lib.sh("systemctl show -p ControlGroup --value " + unit).stdout.strip()
    ids = open(cg + "/cgroup.procs").read().split()
    rss = 0
    for p in ids:
        try:
            with open("/proc/%s/status" % p) as f:
                m = re.search(r"VmRSS:\s+(\d+) kB", f.read())
                rss += int(m.group(1)) if m else 0
        except OSError:
            pass
    return sorted(ids), round(rss / 1024.0, 1), round(int(open(cg + "/memory.current").read()) / 1048576.0, 1)


def med(xs):
    return round(statistics.median(xs), 2) if xs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--unit", required=True)
    ap.add_argument("--minutes", type=float, default=15)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="soak")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    p8k = open(P_8K, encoding="utf-8").read()
    ids0, rss0, cg0 = procs(a.unit)
    health0 = lib.http_code(a.port, "/health")
    t0, deadline, i, rows = lib.time.time(), lib.time.time() + a.minutes * 60, 0, []
    path = "%s/soak-%s.jsonl" % (a.out, a.tag)
    print("SOAK start %s minutes=%s pids=%s health=%s" % (time.strftime("%H:%M:%S"), a.minutes, ids0, health0), flush=True)
    while lib.time.time() < deadline:
        for cat, kind, text, mt in (("short", "short", Q_SHORT, 256), ("longgen", "guide", L2, 1000), ("8k_new", "8k", p8k, 512)):
            if lib.time.time() >= deadline:
                break
            i += 1
            g = lib.gpus()
            ids, rss, cg = procs(a.unit)
            h = lib.http_code(a.port, "/health")
            msg = text if cat == "short" else "nonce-soak-%d-%d\n%s" % (i, lib.time.time_ns(), text)
            r = lib.chat(a.port, msg, mt)
            row = {"i": i, "cat": cat, "kind": kind, "max_tokens": mt, "t_send": r["t_send"],
                   "t_start_min": round((r["t_send"] - t0) / 60.0, 2), **lib.metrics(r), "finish": r["finish"], "error": r["error"],
                   "vram_before": [x["used_mib"] for x in g], "temp_before": [x["temp"] for x in g],
                   "power_before": [x["power_w"] for x in g], "rss_mib_before": rss, "cg_mib_before": cg,
                   "same_pids": ids == ids0, "health_before": h,
                   "temp_after": [x["temp"] for x in lib.gpus()]}
            if r["error"]:
                row["bad"] = True
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            rows.append(row)
            print("SOAK i=%d %-7s t=%sm dec_api=%s ttft=%s gen=%s vram=%s temp=%s rss=%s cg=%s err=%s" % (
                i, cat, row["t_start_min"], row["decode_tok_s_api"], row["ttft_s"], row["completion_tokens"],
                row["vram_before"], row["temp_before"], rss, cg, r["error"]), flush=True)
    ids1, rss1, cg1 = procs(a.unit)
    health1 = lib.http_code(a.port, "/health")
    summ = {"tag": a.tag, "minutes": a.minutes, "requests": len(rows), "errors": sum(1 for x in rows if x.get("bad")),
            "not_ok_finish": ["%s:%s" % (x["i"], x["finish"]) for x in rows if x["finish"] != "length"][:40],
            "health_before_all_200": all(x["health_before"] == 200 for x in rows), "health_end": health1,
            "same_pids_all": all(x["same_pids"] for x in rows) and ids1 == ids0, "pids_start": ids0, "pids_end": ids1,
            "vram_between_min": min(min(x["vram_before"]) for x in rows) if rows else None,
            "vram_between_max": max(max(x["vram_before"]) for x in rows) if rows else None,
            "temp_max": max(max(x["temp_before"] + x["temp_after"]) for x in rows) if rows else None,
            "power_max": max(max(x["power_before"]) for x in rows) if rows else None,
            "rss_mib_first": rss0, "rss_mib_last": rss1, "cg_mib_first": cg0, "cg_mib_last": cg1, "per_cat": {}}
    for cat in ("short", "longgen", "8k_new"):
        xs = [x for x in rows if x["cat"] == cat and x["decode_tok_s_api"]]
        n = len(xs)
        first, last = [x["decode_tok_s_api"] for x in xs[:max(1, n // 3)]], [x["decode_tok_s_api"] for x in xs[n - max(1, n // 3):]]
        m_first, m_last = med(first), med(last)
        summ["per_cat"][cat] = {"n": n, "decode_first": m_first, "decode_last": m_last,
                                "ratio_last_first": round(m_last / m_first, 4) if m_first and m_last else None,
                                "decode_all": med([x["decode_tok_s_api"] for x in xs]),
                                "ttft_first_med": med([x["ttft_s"] for x in xs[:max(1, n // 3)] if x["ttft_s"]]),
                                "ttft_last_med": med([x["ttft_s"] for x in xs[n - max(1, n // 3):] if x["ttft_s"]])}
    cats = list(summ["per_cat"].values())
    summ["degradation_ok"] = bool(cats and all(c["ratio_last_first"] is not None and c["ratio_last_first"] >= 0.95 for c in cats))
    summ["model_stays_loaded"] = bool(rows and (summ["vram_between_min"] or 0) >= 15000)
    summ["temp_le_70"] = bool(summ["temp_max"] is not None and summ["temp_max"] <= 70.0)
    summ["verdict"] = "PASS" if (summ["degradation_ok"] and summ["model_stays_loaded"] and not summ["errors"]
                                 and summ["health_before_all_200"] and summ["same_pids_all"]) else "FAIL"
    json.dump(summ, open("%s/soak-%s.json" % (a.out, a.tag), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("SOAK_END " + json.dumps(summ, ensure_ascii=False), flush=True)
    return 0 if summ["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
