#!/usr/bin/env python3
# s11-analyze.py — Stage 11 stability analysis: telemetry.csv + workload.jsonl -> report numbers.
# Usage: python3 s11-analyze.py [--dir /root/qe-lab/results/s11]
import json, os, argparse, statistics

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/root/qe-lab/results/s11")
    args = ap.parse_args()
    d = args.dir

    # telemetry: ts,t1,t2,p1,p2,u1,u2,m1,m2
    temps, powers, utils = [], [], []
    tmax = 0
    over66 = over68 = 0
    n = 0
    with open(os.path.join(d, "telemetry.csv"), encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split(",")
            if len(parts) < 9 or not parts[0][:2].isdigit():
                continue
            n += 1
            ts = [float(x) for x in parts[1:3]]
            pw = [float(x) for x in parts[3:5]]
            ut = [float(x) for x in parts[5:7]]
            temps += ts; powers += pw; utils += ut
            tmax = max(tmax, max(ts))
            over66 += sum(1 for t in ts if t >= 66)
            over68 += sum(1 for t in ts if t >= 68)
    print(f"telemetry samples: {n} ({n*10}s window)")
    if temps:
        print(f"temp: max={tmax:.1f}C avg={statistics.mean(temps):.1f}C "
              f"samples>=66C: {over66}, >=68C: {over68}")
        print(f"power: max={max(powers):.0f}W avg={statistics.mean(powers):.0f}W")
        print(f"util: avg={statistics.mean(utils):.0f}%")

    # workload jsonl
    rows = []
    errs = 0
    with open(os.path.join(d, "workload.jsonl"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                errs += 1
    print(f"workload records: {len(rows)}, unparseable lines: {errs}")
    if rows:
        pf = [r["prefill_tok_s"] for r in rows if r.get("prefill_tok_s")]
        dec = [r["decode_tok_s"] for r in rows if r.get("decode_tok_s")]
        ttft = [r["ttft_s"] for r in rows if r.get("ttft_s") is not None]
        print(f"prefill tok/s: min={min(pf):.0f} avg={statistics.mean(pf):.0f} max={max(pf):.0f}")
        if dec:
            print(f"decode tok/s: min={min(dec):.0f} avg={statistics.mean(dec):.0f} max={max(dec):.0f}")
        print(f"ttft s: min={min(ttft):.2f} avg={statistics.mean(ttft):.2f} max={max(ttft):.2f}")
        # per-prompt-size breakdown
        by = {}
        for r in rows:
            tag = r.get("tag", "?")
            size = tag.split("-")[-1].replace("fill_", "").replace(".txt", "") if "-" in tag else "?"
            by.setdefault(size, []).append(r)
        for size in sorted(by):
            rs = by[size]
            p = [r["prefill_tok_s"] for r in rs if r.get("prefill_tok_s")]
            dd = [r["decode_tok_s"] for r in rs if r.get("decode_tok_s")]
            line = f"  {size}: n={len(rs)} pf_avg={statistics.mean(p):.0f}" if p else f"  {size}: n={len(rs)}"
            if dd:
                line += f" dec_avg={statistics.mean(dd):.0f}"
            print(line)
        # drift check: first vs second half decode/prefill
        half = len(rows) // 2
        if half > 10:
            p1 = statistics.mean([r["prefill_tok_s"] for r in rows[:half] if r.get("prefill_tok_s")])
            p2 = statistics.mean([r["prefill_tok_s"] for r in rows[half:] if r.get("prefill_tok_s")])
            print(f"drift: prefill avg 1st half={p1:.0f} 2nd half={p2:.0f} ({100*(p2-p1)/p1:+.1f}%)")
    print("S11_ANALYZE_DONE")

if __name__ == "__main__":
    main()