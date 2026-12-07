#!/usr/bin/env python3
# s10-compare.py — Stage 10: compare cand vs stock battery summaries. stdlib only.
# Usage: python3 s10-compare.py --cand results/s10/cand/summary.json --stock results/s10/stock/summary.json
import json, argparse

def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cand", required=True)
    ap.add_argument("--stock", required=True)
    args = ap.parse_args()
    c, s = load(args.cand), load(args.stock)
    ci = {i["name"]: i for i in c["items"]}
    si = {i["name"]: i for i in s["items"]}
    names = sorted(set(ci) | set(si))
    print(f"{'item':<14} {'cand':<10} {'stock':<10} verdict")
    regress = []
    for n in names:
        a = ci.get(n, {}).get("score", "-")
        b = si.get(n, {}).get("score", "-")
        if a == "PASS" and b == "PASS":
            v = "OK (both pass)"
        elif a == "PASS" and b in ("FAIL", "ERROR"):
            v = "CAND better"
        elif b == "PASS" and a in ("FAIL", "ERROR"):
            v = "REGRESSION (stock pass, cand fail)"
            regress.append(n)
        elif a == b:
            v = "same"
        else:
            v = f"diff ({a} vs {b})"
        print(f"{n:<14} {a:<10} {b:<10} {v}")
    print()
    print("cand totals:", c.get("totals"))
    print("stock totals:", s.get("totals"))
    if regress:
        print("GATE FAIL — regressions:", regress)
    else:
        print("GATE OK — no cand regressions vs stock on objective items")

if __name__ == "__main__":
    main()