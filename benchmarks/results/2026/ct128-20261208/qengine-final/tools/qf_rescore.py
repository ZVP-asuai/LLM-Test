#!/usr/bin/env python3
"""qf_rescore.py ROOT — пересобрать scores.json из raw.jsonl текущим qf_scorer
(без GPU-перезапросов). ROOT — /root/qefinal: обходит results-*/*/raw.jsonl."""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import qf_scorer  # noqa: E402

root = sys.argv[1] if len(sys.argv) > 1 else "/root/qefinal"
n = 0
for d in sorted(glob.glob(os.path.join(root, "results-*", "*"))):
    raw = os.path.join(d, "raw.jsonl")
    if not os.path.exists(raw):
        continue
    ans = {}
    for line in open(raw, encoding="utf-8"):
        try:
            j = json.loads(line)
        except json.JSONDecodeError:
            continue
        if j.get("status") == "ok" and (j.get("answer") or "").strip():
            ans["%s-r%d" % (j["task_id"], j["repeat_id"])] = j["answer"]
    scores = {k: qf_scorer.score_task(k.rsplit("-r", 1)[0], t)
              for k, t in ans.items()}
    json.dump(scores, open(os.path.join(d, "scores.json"), "w"),
              ensure_ascii=False, indent=1)
    n += 1
print("RESCORED %d runs" % n)
