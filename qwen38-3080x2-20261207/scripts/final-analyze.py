#!/usr/bin/env python3
"""final-analyze.py — join probe records with telemetry windows.
usage: final-analyze.py <probes.jsonl> <telemetry.csv>
For each probe (ts = end epoch, total_s): window [ts-total_s, ts] from telemetry.
Outputs per-probe: max/avg power, max temp, max VRAM, output tok/J, total tok/J.
"""
import json, sys

def load_telem(path):
    rows = []
    with open(path) as f:
        header = f.readline().strip().split(",")
        for line in f:
            p = line.strip().split(",")
            if len(p) < 9:
                continue
            try:
                rows.append({"ts": int(p[0]), "t1": float(p[1]), "t2": float(p[2]),
                             "p1": float(p[3]), "p2": float(p[4]), "u1": float(p[5]),
                             "u2": float(p[6]), "m1": float(p[7]), "m2": float(p[8])})
            except ValueError:
                continue
    return rows

def window_stats(rows, t0, t1):
    w = [r for r in rows if t0 - 1 <= r["ts"] <= t1 + 1]
    if not w:
        return {}
    pw = [max(r["p1"], r["p2"]) for r in w]
    tp = [max(r["t1"], r["t2"]) for r in w]
    mm = [max(r["m1"], r["m2"]) for r in w]
    return {"power_avg_w": round(sum(pw) / len(pw), 1), "power_max_w": round(max(pw), 1),
            "temp_max_c": round(max(tp), 1), "vram_max_mib": round(max(mm), 0),
            "samples": len(w)}

def main():
    probes_path, telem_path = sys.argv[1], sys.argv[2]
    rows = load_telem(telem_path)
    print(f"telemetry samples: {len(rows)}")
    with open(probes_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            if d.get("tag", "").endswith("-par2"):
                # aggregate record: window from wall_s
                recs = d.get("records", [])
                t1 = max((r.get("ttft_s") or 0) for r in recs) if recs else 0
                print(json.dumps({"tag": d["tag"], "wall_s": d.get("wall_s"),
                                  "agg_decode": d.get("aggregate_decode_tok_s"),
                                  "agg_prefill": d.get("aggregate_prefill_tok_s")}))
                continue
            ts = d.get("ts")
            total = d.get("total_s")
            ct = d.get("completion_tokens") or 0
            pt = d.get("prompt_tokens") or 0
            out = {"tag": d.get("tag"), "prefill_tok_s": d.get("prefill_tok_s"),
                   "decode_tok_s": d.get("decode_tok_s"), "ttft_s": d.get("ttft_s"),
                   "first_visible_s": d.get("first_visible_s"), "total_s": total,
                   "prompt_tokens": pt, "completion_tokens": ct,
                   "finish_reason": d.get("finish_reason")}
            if ts and total:
                out.update(window_stats(rows, ts - total, ts))
                w = out.get("power_avg_w")
                if w and total > 0:
                    out["out_tok_per_j"] = round(ct / (w * total), 4)
                    out["all_tok_per_j"] = round((pt + ct) / (w * total), 4)
            print(json.dumps(out, ensure_ascii=False))

if __name__ == "__main__":
    main()