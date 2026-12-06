#!/usr/bin/env python3
"""lc_summarize.py — сводка результатов CT128-QWEN4-LC128K-v1 (rev2).

Читает /root/lc128k/results/<engine>/{raw.jsonl,scores.json,run.json} и
печатает compact JSON: на движок — префилл/декод/TTFT/e2e (оба повтора, среднее,
разброс), качество (pass по задачам, балл lc06), энергия (J/запрос, J/токен),
температура/мощность, стабильность. Полный prompt не читается.
usage: python3 -I lc_summarize.py [--results DIR] [--out summary.json]
"""
import argparse
import json
import os
import statistics


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.fmean(xs), 2) if xs else None


def spread(xs):
    xs = [x for x in xs if x is not None]
    return round(max(xs) - min(xs), 2) if len(xs) > 1 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="/root/lc128k/results")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    engines = {}
    for eid in sorted(os.listdir(args.results)):
        d = os.path.join(args.results, eid)
        raw_p = os.path.join(d, "raw.jsonl")
        if not os.path.isdir(d) or not os.path.exists(raw_p):
            continue
        run = {}
        try:
            run = json.load(open(os.path.join(d, "run.json")))
        except Exception:
            pass
        scores = {}
        try:
            scores = json.load(open(os.path.join(d, "scores.json")))
        except Exception:
            pass
        recs = []
        for line in open(raw_p, encoding="utf-8"):
            try:
                recs.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        ok = [r for r in recs if r.get("status") == "ok"]
        err = [r for r in recs if r.get("status") == "error"]
        per_task = {}
        for r in recs:
            k = "%s-r%d" % (r.get("task_id"), r.get("repeat_id", 0))
            sc = scores.get(k, {})
            g = r.get("gpu") or {}
            ct = (r.get("usage") or {}).get("completion_tokens")
            e = g.get("gpu_energy_j")
            per_task[k] = {
                "status": r.get("status"),
                "ttft_engine": r.get("ttft_engine_s"),
                "ttft_visible": r.get("ttft_visible_s"),
                "prefill_tps": r.get("effective_prefill_tps"),
                "decode_tps": r.get("decode_tps"),
                "e2e_s": r.get("total_s"),
                "ptok": (r.get("usage") or {}).get("prompt_tokens"),
                "ctok": ct,
                "cached_tokens": r.get("cached_tokens"),
                "prompt_ok": r.get("gen_tokens_with_template"),
                "sha_ok": r.get("sha_matches_gen"),
                "pass": bool(sc.get("pass")) if sc else None,
                "score10": sc.get("score") if "score" in sc else None,
                "energy_j": e,
                "j_per_tok": round(e / ct, 1) if e and ct else None,
                "err": (r.get("error") or "")[:120] if r.get("status") == "error" else None,
            }
        engines[eid] = {
            "group": run.get("group"), "run_status": run.get("status"),
            "spec_expected": run.get("speculative_expected"),
            "spec_log_lines": run.get("spec_log_lines", [])[:3],
            "conditions_final": run.get("conditions_final"),
            "n_ok": len(ok), "n_error": len(err), "n_total": len(recs),
            "prefill_tps_mean": mean([r["prefill_tps"] for r in per_task.values()]),
            "prefill_spread": spread([r["prefill_tps"] for r in per_task.values()]),
            "decode_tps_mean": mean([r["decode_tps"] for r in per_task.values()]),
            "decode_spread": spread([r["decode_tps"] for r in per_task.values()]),
            "ttft_engine_mean": mean([r["ttft_engine"] for r in per_task.values()]),
            "ttft_visible_mean": mean([r["ttft_visible"] for r in per_task.values()]),
            "e2e_mean": mean([r["e2e_s"] for r in per_task.values()]),
            "quality_pass": sum(1 for v in per_task.values() if v["pass"] is True),
            "quality_of": sum(1 for v in per_task.values() if v["pass"] is not None),
            "rubric_lc06_mean": mean([v["score10"] for k, v in per_task.items()
                                      if k.startswith("lc06") and v.get("score10") is not None]),
            "words_lc06_mean": mean([
                (scores.get(k, {}) or {}).get("word_count")
                for k in per_task if k.startswith("lc06")]),
            "pass_tasks": sorted(k for k, v in per_task.items() if v["pass"]),
            "fail_tasks": sorted(k for k, v in per_task.items() if v["pass"] is False),
            "energy_j_mean": mean([r["energy_j"] for r in per_task.values()]),
            "j_per_tok_mean": mean([r["j_per_tok"] for r in per_task.values()]),
            "max_temp_c": mean([v["ptok"] for v in []]) or None,
            "per_task": per_task,
        }
        # температура — из run.json watchdog
        wt = (run.get("gpu_watch") or {}).get("max_temp_c")
        engines[eid]["max_temp_c"] = wt
    # лидеры (по задачам, которые есть у движка; сравнение корректно по общему
    # подмножеству задач — контролёр выбирает руками, здесь справочные макс/мин)
    def best(key, fn):
        cand = {e: v[key] for e, v in engines.items()
                if v[key] is not None and v["n_ok"] >= 2}
        return fn(cand, key=lambda k: cand[k]) if cand else None
    out = {"generated": "lc_summarize.py/1",
           "leaders": {"prefill": best("prefill_tps_mean", max),
                       "decode": best("decode_tps_mean", max),
                       "ttft": best("ttft_engine_mean", min),
                       "e2e": best("e2e_mean", min),
                       "j_per_tok": best("j_per_tok_mean", min),
                       "quality": max(engines, key=lambda e: (
                           engines[e]["quality_pass"], engines[e]["n_ok"]))
                       if engines else None},
           "engines": engines}
    s = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        open(args.out, "w", encoding="utf-8").write(s)
        print("WROTE %s" % args.out)
    else:
        # компактная таблица + полный json не печатаем — только таблицу
        hdr = ("%-22s %-11s %3s %3s %8s %8s %8s %8s %7s %8s %8s" %
               ("engine", "group", "ok", "err", "prefill", "decode",
                "ttft_s", "e2e_s", "qual", "J/req", "maxT"))
        print(hdr)
        for e, v in engines.items():
            print("%-22s %-11s %3d %3d %8s %8s %8s %8s %3d/%-2d %8s %8s" % (
                e, str(v["group"]), v["n_ok"], v["n_error"],
                v["prefill_tps_mean"], v["decode_tps_mean"],
                v["ttft_engine_mean"], v["e2e_mean"],
                v["quality_pass"], v["quality_of"],
                v["energy_j_mean"], v["max_temp_c"]))


if __name__ == "__main__":
    main()
