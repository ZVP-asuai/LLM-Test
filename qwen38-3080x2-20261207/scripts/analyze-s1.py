#!/usr/bin/env python3
# analyze-s1.py — Stage 1 baseline analysis: parse bench jsonl + clean telemetry, emit a markdown table.
# Usage: python3 analyze-s1.py --jsonl results/s1-base.jsonl --telemetry results/s1-telemetry-clean.csv
import json, argparse, collections

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", required=True)
    ap.add_argument("--telemetry", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    # --- bench results grouped by size ---
    by_size = collections.defaultdict(list)
    with open(args.jsonl, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            size = r["tag"].split("-", 1)[1]  # s1-8k -> 8k
            by_size[size].append(r)

    order = ["8k", "32k", "64k", "128k", "192k", "255k"]
    sizes = [s for s in order if s in by_size] + [s for s in by_size if s not in order]

    def avg(rows, key):
        vals = [r[key] for r in rows if r.get(key) is not None]
        return sum(vals) / len(vals) if vals else None

    def fmt(v, nd=1):
        return ("%" + "." + str(nd) + "f") % v if v is not None else "—"

    lines = []
    lines.append("| ctx | prompt_tok | completion_tok | TTFT s | answer_TTFT s | prefill tok/s | decode tok/s | total s |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for s in sizes:
        rows = by_size[s]
        pt = avg(rows, "prompt_tokens"); ct = avg(rows, "completion_tokens")
        ttft = avg(rows, "ttft_s"); atft = avg(rows, "answer_ttft_s")
        pf = avg(rows, "prefill_tok_s"); dc = avg(rows, "decode_tok_s"); tot = avg(rows, "total_s")
        lines.append("| %s | %d | %d | %s | %s | %s | %s | %s |" % (
            s, round(pt) if pt else 0, round(ct) if ct else 0,
            fmt(ttft, 2), fmt(atft, 2), fmt(pf, 0), fmt(dc, 1), fmt(tot, 2)))

    # --- telemetry peaks ---
    peak = ""
    if args.telemetry:
        pw = collections.defaultdict(float); tp = collections.defaultdict(float)
        ut = collections.defaultdict(float)
        try:
            with open(args.telemetry, encoding="utf-8", errors="replace") as f:
                for line in f:
                    parts = [p.strip() for p in line.split(",")]
                    # nvidia-smi timestamp format is locale-dependent (2026-12-07 or 2026/12/07);
                    # identify data rows by the power field ending in "W", not by the date format.
                    if len(parts) < 7 or not parts[2].endswith("W"):
                        continue
                    try:
                        idx = int(parts[1])
                        p = float(parts[2][:-1].strip())
                        t = float(parts[3])
                        u = float(parts[5].replace(" %", ""))
                    except ValueError:
                        continue
                    pw[idx] = max(pw[idx], p); tp[idx] = max(tp[idx], t); ut[idx] = max(ut[idx], u)
            seg = []
            for i in sorted(pw):
                seg.append("GPU%d: peak %.0f W, %.1f C, util %.0f%%" % (i, pw[i], tp[i], ut[i]))
            peak = "; ".join(seg)
        except FileNotFoundError:
            peak = "(telemetry file not found)"

    out = "\n".join(lines)
    if peak:
        out += "\n\n**Telemetry peaks (clean capture, late phases):** " + peak
    print(out)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(out + "\n")

if __name__ == "__main__":
    main()