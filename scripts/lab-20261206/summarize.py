#!/usr/bin/env python3
# summarize.py — сводка по одному или нескольким JSONL от run-battery.py.
# Python pass 1 по каждому заданию: медианы ttft/total/decode по повторам, доля pass,
# список фейлов. Только stdlib. Запуск: python3 summarize.py f1.jsonl [f2.jsonl ...]
import json, sys, statistics as st
from collections import defaultdict

def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 2) if xs else "—"  # строка: печатается и в пустых записях (запуск на мёртвом порте)

def pct(xs, q):
    # q в долях (0.5=p50, 0.95=p95); маленький выборку медиана/перцентиль считаем честно поsorted
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return "—"
    if len(xs) == 1:
        return round(xs[0], 2)
    idx = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return round(xs[idx], 2)

def main():
    rows = defaultdict(list)
    for f in sys.argv[1:]:
        for line in open(f, encoding="utf-8"):
            line = line.strip()
            if line:
                rec = json.loads(line)
                rows[rec["task"]].append(rec)
    tasks = sorted(rows)
    print(f"{'task':<15} {'runs':>4} {'pass%':>6} {'ttft_med':>8} {'total_med':>9} "
          f"{'dec_p50':>8} {'dec_p95':>8}  fails")
    for t in tasks:
        rs = rows[t]
        p = sum(1 for r in rs if r.get("verdict") == "pass")
        fails = sorted({str(r["verdict"]) for r in rs if str(r.get("verdict", "")).startswith("fail")})
        dec = [r.get("decode_tps") for r in rs]
        print(f"{t:<15} {len(rs):>4} {round(100*p/len(rs)):>6} {med([r.get('ttft_s') for r in rs]):>8} "
              f"{med([r.get('total_s') for r in rs]):>9} {pct(dec, 0.5):>8} {pct(dec, 0.95):>8}  {'; '.join(fails)}")

if __name__ == "__main__":
    main()
