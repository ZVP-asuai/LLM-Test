#!/usr/bin/env python3
# analyze-totals.py — total-time comparison of two bench series (e.g. tp vs pp).
# Generalizes the tp/pp totals math: for each context size, averages total_s and
# derives prefill/decode component seconds, then prints the speed ratio.
# Usage: python3 analyze-totals.py BASE.jsonl OTHER.jsonl [label_base label_other]
import json, collections, sys

def load(path):
    by = collections.defaultdict(list)
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line:
            r = json.loads(line)
            by[r["tag"].rsplit("-", 1)[-1]].append(r)
    return by

def avg(rows, key):
    v = [r[key] for r in rows if r.get(key) is not None]
    return sum(v) / len(v) if v else None

def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    base = load(sys.argv[1])
    other = load(sys.argv[2])
    lb = sys.argv[3] if len(sys.argv) > 3 else "base"
    lo = sys.argv[4] if len(sys.argv) > 4 else "other"
    sizes = ["8k", "32k", "64k", "128k", "192k", "255k"]
    all_sizes = [s for s in sizes if s in base or s in other]
    all_sizes += sorted((set(base) | set(other)) - set(sizes))
    print(f"ctx | {lb}_total | {lo}_total | {lb}/{lo}_total | {lo}_pf_s | {lo}_dec_s | {lo}_pf_tps | {lo}_dec_tps")
    for s in all_sizes:
        if s not in base or s not in other:
            continue
        bt = avg(base[s], "total_s"); ot = avg(other[s], "total_s")
        print("%s | %.2f | %.2f | %.2fx | %.2f | %.2f | %.0f | %.1f" % (
            s, bt, ot, bt / ot,
            avg(other[s], "prompt_tokens") / avg(other[s], "prefill_tok_s"),
            avg(other[s], "decode_span_s"),
            avg(other[s], "prefill_tok_s"), avg(other[s], "decode_tok_s")))

if __name__ == "__main__":
    main()