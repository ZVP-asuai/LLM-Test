import glob
import json
for d in sorted(glob.glob("/root/qefinal/results-lc02b-*K/qf-final")):
    recs = [json.loads(l) for l in open(d + "/raw.jsonl", encoding="utf-8")]
    sc = json.load(open(d + "/scores.json", encoding="utf-8"))
    print(d.split("/")[-2],
          [(r["repeat_id"], r.get("finish_reason"), r.get("ttft_engine_s"),
            (r.get("usage") or {}).get("completion_tokens")) for r in recs],
          {k: v.get("pass") for k, v in sc.items()})
