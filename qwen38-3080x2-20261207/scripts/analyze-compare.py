#!/usr/bin/env python3
# analyze-compare.py — side-by-side comparison of parallel modes (tp/pp/auto) for Stage 2.
# Each series is a bench jsonl (same schema as bench-qe.py output). Groups by context size.
# Usage: python3 analyze-compare.py --series tp=results/s1-base.jsonl pp=results/s2-pp.jsonl [auto=results/s2-auto.jsonl]
import json, argparse, collections

def load(path):
    by = collections.defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            size = r["tag"].split("-", 1)[1]  # s2-pp-8k -> pp-8k ... but tag is "s2-pp-8k"; size = last token
            # tag format: <run>-<size> where run may contain dashes (s1, s2-pp). Take the part after the last '-'.
            size = r["tag"].rsplit("-", 1)[-1]
            by[size].append(r)
    return by

def avg(rows, key):
    vals = [r[key] for r in rows if r.get(key) is not None]
    return sum(vals) / len(vals) if vals else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", nargs="+", required=True, help="label=path.jsonl (repeatable)")
    ap.add_argument("--base", default=None, help="label of the baseline series for ratio columns")
    args = ap.parse_args()

    series = []
    for s in args.series:
        label, path = s.split("=", 1)
        series.append((label, load(path)))

    order = ["8k", "32k", "64k", "128k", "192k", "255k"]
    all_sizes = set()
    for _, by in series:
        all_sizes.update(by.keys())
    sizes = [s for s in order if s in all_sizes] + [s for s in all_sizes if s not in order]

    base_label = args.base or series[0][0]
    base_by = dict(series).get(base_label)

    # header
    hdr = ["ctx"]
    for label, _ in series:
        hdr += [f"{label} prefill", f"{label} decode"]
        if label != base_label:
            hdr += [f"{label}/{base_label} pf", f"{label}/{base_label} dec"]
    lines = ["| " + " | ".join(hdr) + " |"]
    lines.append("|" + "---:|" * len(hdr))

    def cell(v, nd=0):
        return ("%" + "." + str(nd) + "f") % v if v is not None else "—"

    for s in sizes:
        row = [s]
        base_pf = base_dc = None
        pf_by_label = {}
        dc_by_label = {}
        for label, by in series:
            rows = by.get(s, [])
            pf = avg(rows, "prefill_tok_s"); dc = avg(rows, "decode_tok_s")
            pf_by_label[label] = pf; dc_by_label[label] = dc
            if label == base_label:
                base_pf, base_dc = pf, dc
        for label, _ in series:
            pf = pf_by_label[label]; dc = dc_by_label[label]
            row += [cell(pf), cell(dc, 1)]
            if label != base_label:
                rp = (pf / base_pf) if (pf and base_pf) else None
                rd = (dc / base_dc) if (dc and base_dc) else None
                row += [cell(rp, 2) + "×" if rp else "—", cell(rd, 2) + "×" if rd else "—"]
        lines.append("| " + " | ".join(row) + " |")

    print("\n".join(lines))

if __name__ == "__main__":
    main()