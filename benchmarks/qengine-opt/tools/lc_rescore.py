#!/usr/bin/env python3
"""lc_rescore.py — пересборка scores.json из последних ok-ответов текущей
версией lc_scorer (без GPU-перезапросов; raw.jsonl — append-log, последний
запись на (task,repeat) выигрывает). Перескор обязателен после правок скорера,
чтобы все участники оценивались одной методикой.
usage: python3 -I tools/lc_rescore.py [results_dir]"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lc_scorer  # noqa: E402


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "/root/lc128k/results"
    for eid in sorted(os.listdir(root)):
        d = os.path.join(root, eid)
        raw = os.path.join(d, "raw.jsonl")
        if not os.path.isdir(d) or not os.path.exists(raw):
            continue
        latest = {}
        for line in open(raw, encoding="utf-8"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("status") != "ok" or not r.get("answer"):
                continue
            k = "%s-r%d" % (r.get("task_id"), r.get("repeat_id", 0))
            latest[k] = r
        out = {}
        for k, r in sorted(latest.items()):
            out[k] = lc_scorer.score_task(r["task_id"], r.get("answer") or "")
        with open(os.path.join(d, "scores.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        n_pass = sum(1 for v in out.values() if v.get("pass"))
        print("%-22s %2d scored, %2d pass" % (eid, len(out), n_pass))


if __name__ == "__main__":
    main()
