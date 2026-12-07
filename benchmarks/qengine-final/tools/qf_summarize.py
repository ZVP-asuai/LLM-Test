#!/usr/bin/env python3
"""qf_summarize.py ROOT — сводка CT128-QE-FINAL-v1 в qf-summary.json.

ROOT содержит: results-ladder-<K>K/<engine>/, results-opt-<engine>-<K>K/,
verify.json, probe-warm.json. Для каждого прогона:
- холодные строки = status ok, finish=stop, warm_leak=False; остальные — в
  excl с причиной (truncated/error/warm_leak/incomplete);
- медианы по 2 повторам для каждой задачи;
- tele2.csv (PCIe rx/tx, CPU%, MemAvailable) усредняется по окну запроса
  [t_start_epoch, t_end_epoch];
- quality: pass по scores.json (код = selfcheck+независимые тесты).
"""
import csv
import glob
import json
import os
import statistics
import sys
import time


def parse_ts(s):
    try:
        return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return None


def tele2_window(path, t0, t1):
    agg = {}
    if not os.path.exists(path):
        return {"tele2_err": "missing"}   # ТЗ §5.5: N/A с причиной, не тишина
    try:
        rows = []
        with open(path, newline="", encoding="utf-8") as f:
            rd = csv.DictReader(f)
            for r in rd:
                ts = parse_ts(r.get("timestamp", ""))
                if ts is None or not (t0 - 1 <= ts <= t1 + 1):
                    continue
                rows.append(r)
        for k in ("pcie_rx_mb_s", "pcie_tx_mb_s", "cpu_pct"):
            vals = [float(r[k]) for r in rows
                    if r.get(k) not in (None, "", "N/A")]
            if vals:
                agg["avg_" + k] = round(sum(vals) / len(vals), 1)
                agg["max_" + k] = max(vals)
        av = [float(r["mem_avail_mib"]) for r in rows
              if r.get("mem_avail_mib") not in (None, "", "N/A")]
        if av:
            agg["min_mem_avail_mib"] = min(av)
    except Exception as e:   # ТЗ §5.5: ошибки парсинга видны в отчёте
        agg["tele2_err"] = ("%s:%s" % (type(e).__name__, e))[:140]
    return agg


def med(vals):
    vals = [v for v in vals if v is not None]
    return round(statistics.median(vals), 3) if vals else None


def one_run(d, window_k, kind, engine):
    raw = os.path.join(d, "raw.jsonl")
    if not os.path.exists(raw):
        return None
    scores = {}
    sp = os.path.join(d, "scores.json")
    if os.path.exists(sp):
        scores = json.load(open(sp, encoding="utf-8"))
    toks = {}
    tp = os.path.join(d, "tokens.json")
    if os.path.exists(tp):
        toks = json.load(open(tp, encoding="utf-8"))
    recs, excl = [], []
    for line in open(raw, encoding="utf-8"):
        try:
            j = json.loads(line)
        except json.JSONDecodeError:
            continue
        k = "%s-r%d" % (j.get("task_id"), j.get("repeat_id", -1))
        st = j.get("status")
        if st != "ok":
            excl.append({"key": k, "reason": j.get("incomplete_reason") or
                         j.get("error") or st})
            continue
        if j.get("warm_leak"):
            excl.append({"key": k, "reason": "warm_leak cached=%s" % j.get("cached_tokens")})
            continue
        if j.get("finish_reason") == "length":
            excl.append({"key": k, "reason": "truncated"})
            continue
        gpu = j.get("gpu") or {}
        t2 = tele2_window(os.path.join(d, "tele2.csv"),
                          j.get("t_start_epoch") or 0, j.get("t_end_epoch") or 0)
        tk = toks.get(k) or {}
        sc = scores.get(k) or {}
        rec = {"key": k, "task_id": j["task_id"], "repeat": j["repeat_id"],
               "ttft_s": j.get("ttft_engine_s"), "ttft_vis_s": j.get("ttft_visible_s"),
               "prefill_tps": j.get("effective_prefill_tps"),
               "decode_tps": j.get("decode_tps"), "total_s": j.get("total_s"),
               "prompt_tokens": (j.get("usage") or {}).get("prompt_tokens"),
               "completion_tokens": (j.get("usage") or {}).get("completion_tokens"),
               "visible_tokens": tk.get("visible_tokens"),
               "reasoning_tokens_est": tk.get("reasoning_tokens_est"),
               "energy_j": gpu.get("gpu_energy_j"), "avg_power_w": gpu.get("avg_power_w"),
               "max_temp_c": gpu.get("max_temp_c"),
               "max_memtemp_c": gpu.get("max_memtemp_c"),
               "max_used_mib": gpu.get("max_used_mib"),
               "spec_last": j.get("spec_last"),
               # ТЗ §5.7: обязательные поля записи
               "finish_reason": j.get("finish_reason"),
               "cached_tokens": j.get("cached_tokens"),
               "reasoning_effort_sent": j.get("reasoning_effort_sent")}
        rec.update(t2)
        if sc:
            rec["pass"] = bool(sc.get("pass"))
            for extra in ("rubric_score", "indep_pass", "self_pass", "fields_ok"):
                if extra in sc:
                    rec[extra] = sc[extra]
        recs.append(rec)
    tasks = sorted(set(r["task_id"] for r in recs))
    per_task = {}
    for t in tasks:
        rs = [r for r in recs if r["task_id"] == t]
        num = lambda key: med([r.get(key) for r in rs])
        per_task[t] = {
            "n": len(rs), "pass_n": sum(1 for r in rs if r.get("pass")),
            "ttft_s": num("ttft_s"), "prefill_tps": num("prefill_tps"),
            "decode_tps": num("decode_tps"), "total_s": num("total_s"),
            "energy_j": num("energy_j"), "visible_tokens": num("visible_tokens"),
            "reasoning_tokens_est": num("reasoning_tokens_est"),
            "avg_power_w": num("avg_power_w"), "max_temp_c": max(
                [r.get("max_temp_c") or 0 for r in rs] or [None]) if rs else None,
            "max_memtemp_c": max([r.get("max_memtemp_c") or 0 for r in rs] or [None]) if rs else None,
            "avg_pcie_tx_mb_s": num("avg_pcie_tx_mb_s"),
            "avg_pcie_rx_mb_s": num("avg_pcie_rx_mb_s"),
            # ТЗ §5.5: tele2_window возвращает avg_cpu_pct — читать то же имя
            "avg_cpu_pct": num("avg_cpu_pct"),
            "min_mem_avail_mib": num("min_mem_avail_mib"),
            "spec_last": [r.get("spec_last") for r in rs if r.get("spec_last")],
        }
    runjson = {}
    rp = os.path.join(d, "run.json")
    if os.path.exists(rp):
        rj = json.load(open(rp, encoding="utf-8"))
        runjson = {"status": rj.get("status"),
                   "conditions_final": rj.get("conditions_final"),
                   "startup_evidence": rj.get("engine_startup_evidence"),
                   "config_check": rj.get("config_check"),
                   "engine_id": rj.get("engine_id"),
                   "context": rj.get("context"),
                   "env": rj.get("env"),
                   "runner": rj.get("runner"),
                   "startup_s": rj.get("startup_s")}
    return {"kind": kind, "engine": engine, "window_k": window_k,
            "run": runjson, "per_task": per_task, "rows": recs, "excl": excl}


def manifest_check(root, runs):
    """ТЗ §5.6: план берётся из tasks-final.json (windows + code_windows ×
    repeats), а не «сколько файлов нашлось»."""
    o = {"source": "tasks-final.json", "repeats": 2, "windows": [], "error": None}
    try:
        man = json.load(open(os.path.join(root, "tasks-final.json"),
                             encoding="utf-8"))
    except Exception as e:
        o["error"] = str(e)[:140]
        return o
    rep = int(man.get("repeats", 2))
    o["repeats"] = rep
    ids = [t.get("id") for t in man.get("tasks", [])]
    noncode = [t for t in ids if not str(t).startswith("code")]
    code = [t for t in ids if str(t).startswith("code")]
    cw = set(man.get("code_windows", []))
    for W in man.get("windows", []):
        k = "%dK" % (W // 1024)
        planned = (len(noncode) + (len(code) if W in cw else 0)) * rep
        done = passed = excl = trunc = oom = dup = 0
        for r in runs:
            if r["kind"] != "ladder" or r["window_k"] != k:
                continue
            seen = {}
            for row in r["rows"]:
                done += 1
                passed += 1 if row.get("pass") else 0
                seen[row["key"]] = seen.get(row["key"], 0) + 1
            dup += sum(v - 1 for v in seen.values() if v > 1)
            for e in r["excl"]:
                excl += 1
                reason = str(e.get("reason", ""))
                if reason.startswith("truncat"):
                    trunc += 1
                elif "CUDA" in reason.upper() or "OOM" in reason.upper():
                    oom += 1
        o["windows"].append({"window_k": k, "planned": planned,
                             "completed": done, "passed": passed,
                             "excluded": excl, "truncated": trunc,
                             "cuda_oom": oom, "retries": dup})
    o["planned_total"] = sum(w["planned"] for w in o["windows"])
    o["completed_total"] = sum(w["completed"] for w in o["windows"])
    return o


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "/root/qefinal"
    out = {"benchmark_id": "CT128-QE-FINAL-v1", "runs": [], "files": {}}
    for d in sorted(glob.glob(os.path.join(root, "results-ladder-*K", "*"))):
        kk = d.split("results-ladder-")[1].split("/")[0]
        r = one_run(d, kk, "ladder", d.split("/")[-1])
        if r:
            out["runs"].append(r)
    for d in sorted(glob.glob(os.path.join(root, "results-opt-*K", "*"))):
        parts = d.split(os.sep)
        eng = parts[-1]                       # каталог движка — надёжнее парсинга имени
        kk = parts[-2].replace("results-opt-", "").rsplit("-", 1)[-1]
        r = one_run(d, kk, "opt", eng)
        if r:
            out["runs"].append(r)
    for d in sorted(glob.glob(os.path.join(root, "results-lc02b-*K", "*"))):
        kk = d.split("results-lc02b-")[1].split(os.sep)[0]
        r = one_run(d, kk, "lc02b", d.split(os.sep)[-1])
        if r:
            out["runs"].append(r)
    for d in sorted(glob.glob(os.path.join(root, "results-ab174-*K", "*"))):
        kk = d.split("results-ab174-")[1].split(os.sep)[0]
        r = one_run(d, kk, "ab174", d.split(os.sep)[-1])
        if r:
            out["runs"].append(r)
    extra_files = ["verify.json", "verify2.json", "verify174.json",
                   "probe-warm.json", "probe-warm-r1.json",
                   "probe-warm512-v2.json", "probe-warm512-v2-174.json",
                   "release-173.json", "release-174.json"]
    extra_files += [os.path.basename(p) for p in
                    sorted(glob.glob(os.path.join(root, "par-*.json")))]
    for f in extra_files:
        p = os.path.join(root, f)
        if os.path.exists(p):
            out["files"][f] = json.load(open(p, encoding="utf-8"))
    out["manifest_check"] = manifest_check(root, out["runs"])
    json.dump(out, open(os.path.join(root, "qf-summary.json"), "w"),
              ensure_ascii=False, indent=1)
    mc = out["manifest_check"]
    print("WROTE %s runs=%d planned=%s completed=%s%s" % (
        os.path.join(root, "qf-summary.json"), len(out["runs"]),
        mc.get("planned_total"), mc.get("completed_total"),
        (" ERR:" + mc["error"]) if mc.get("error") else ""))


if __name__ == "__main__":
    main()
