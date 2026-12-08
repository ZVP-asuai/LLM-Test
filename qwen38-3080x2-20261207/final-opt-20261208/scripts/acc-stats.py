#!/usr/bin/env python3
"""acc-stats.py — SpecDecoding acceptance по длинам контекста из серверного лога.
usage: acc-stats.py <server.log>
Пары: "prompt eval time ... / N tokens" + следующая за ней "SpecDecoding metrics: ...".
Агрегация по бакетам размера промпта: mean acceptance length, rate, MTP%/lookup%, steps.
"""
import re, sys

def main():
    path = sys.argv[1]
    pairs = []
    n = None
    for line in open(path, encoding="utf-8", errors="replace"):
        m = re.search(r"prompt eval time =.*?/\s*(\d+) tokens", line)
        if m:
            n = int(m.group(1))
            continue
        m = re.search(r"Mean acceptance length: ([\d.]+).*?acceptance rate: ([\d.]+)% \(MTP (\d+)/(\d+), lookup (\d+)/(\d+), (\d+) steps", line)
        if m and n:
            pairs.append((n, float(m.group(1)), float(m.group(2)),
                          int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6)), int(m.group(7))))
            n = None
    buckets = {}
    for p in pairs:
        ntok = p[0]
        b = ("8k" if ntok < 20000 else "32k" if ntok < 50000 else "64k" if ntok < 100000 else
             "128k" if ntok < 160000 else "192k" if ntok < 230000 else "255k")
        buckets.setdefault(b, []).append(p)
    print(f"{'size':>5} {'n_req':>5} {'acc_len':>8} {'rate%':>6} {'MTP%':>6} {'LKP%':>6} {'steps':>6}")
    for b in ["8k", "32k", "64k", "128k", "192k", "255k"]:
        rs = buckets.get(b, [])
        if not rs:
            continue
        al = sum(r[1] for r in rs) / len(rs)
        rate = sum(r[2] for r in rs) / len(rs)
        mtp = 100 * sum(r[3] for r in rs) / max(1, sum(r[4] for r in rs))
        lk = 100 * sum(r[5] for r in rs) / max(1, sum(r[6] for r in rs))
        st = sum(r[7] for r in rs) / len(rs)
        print(f"{b:>5} {len(rs):>5} {al:>8.2f} {rate:>6.1f} {mtp:>6.1f} {lk:>6.1f} {st:>6.1f}")
    print("total requests:", len(pairs))
    # per-request detail для длинных (poslednie 12 zapisej)
    print("\n=== last 12 requests (ntok, acc_len, rate%, MTP a/b, LKP a/b, steps) ===")
    for p in pairs[-12:]:
        print(p)

if __name__ == "__main__":
    main()