#!/usr/bin/env python3
"""stage12-analyze.py — join probes with stage12 telemetry (GPU-interleaved columns).
usage: stage12-analyze.py <telemetry.csv> <probes.jsonl> [...]
Telemetry columns (by position, header unreliable):
  ts,t1,p1,u1,m1,cg1,cm1,t2,p2,u2,m2,cg2,cm2
Per-probe: metrics + power/temp/vram/clocks in window [ts-total_s, ts].
cache_hit flag: prefill_tok_s > 10000 (prefix-cache hit, excluded from summary).
Summary table by mode/size (tags pl<PL>-<size>-r<n>).
"""
import json, sys, re
from collections import defaultdict

def load_telem(path):
    rows = []
    with open(path) as f:
        f.readline()
        for line in f:
            p = line.strip().split(",")
            if len(p) < 13:
                continue
            try:
                rows.append({"ts": int(p[0]),
                    "t1": float(p[1]), "p1": float(p[2]), "u1": float(p[3]),
                    "m1": float(p[4]), "cg1": float(p[5]), "cm1": float(p[6]),
                    "t2": float(p[7]), "p2": float(p[8]), "u2": float(p[9]),
                    "m2": float(p[10]), "cg2": float(p[11]), "cm2": float(p[12])})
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
    cg = [max(r["cg1"], r["cg2"]) for r in w]
    cm = [max(r["cm1"], r["cm2"]) for r in w]
    return {"power_avg_w": round(sum(pw) / len(pw), 1), "power_max_w": round(max(pw), 1),
            "temp_max_c": round(max(tp), 1), "vram_max_mib": round(max(mm), 0),
            "clk_g_max_mhz": round(max(cg), 0), "clk_m_max_mhz": round(max(cm), 0),
            "samples": len(w)}

def main():
    rows = load_telem(sys.argv[1])
    print(f"telemetry samples: {len(rows)}")
    summary = defaultdict(list)
    for path in sys.argv[2:]:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                d = json.loads(line)
                ts = d.get("ts"); total = d.get("total_s")
                ct = d.get("completion_tokens") or 0
                pt = d.get("prompt_tokens") or 0
                out = {"tag": d.get("tag"), "prefill_tok_s": d.get("prefill_tok_s"),
                       "decode_tok_s": d.get("decode_tok_s"), "ttft_s": d.get("ttft_s"),
                       "first_visible_s": d.get("first_visible_s"), "total_s": total,
                       "prompt_tokens": pt, "completion_tokens": ct,
                       "finish_reason": d.get("finish_reason")}
                if out["prefill_tok_s"] and out["prefill_tok_s"] > 10000:
                    out["cache_hit"] = True
                if ts and total:
                    out.update(window_stats(rows, ts - total, ts))
                    pw = out.get("power_avg_w")
                    if pw and total > 0:
                        out["out_tok_per_j"] = round(ct / (pw * total), 4)
                        out["all_tok_per_j"] = round((pt + ct) / (pw * total), 4)
                print(json.dumps(out, ensure_ascii=False))
                tag = out.get("tag") or ""
                m = re.match(r"pl(\S+?)-(\S+?)-r\d+$", tag)
                if m and not out.get("cache_hit"):
                    summary[(m.group(1), m.group(2))].append(out)
    print("\n=== SUMMARY by mode/size (cold probes only, excl. warmup & cache hits) ===")
    hdr = f"{'mode':>5} {'size':>6} {'n':>2} {'pf_avg':>8} {'dec_avg':>8} {'ttft_avg':>9} {'pwr_avg':>8} {'pwr_max':>8} {'tmax':>6} {'clkG':>6} {'tokJ_out':>9} {'tokJ_all':>9}"
    print(hdr)
    def avg(l):
        return round(sum(l) / len(l), 1) if l else "-"
    for (mode, size), recs in sorted(summary.items(), key=lambda x: (x[0][0], x[0][1])):
        pf = [r["prefill_tok_s"] for r in recs if r.get("prefill_tok_s")]
        dec = [r["decode_tok_s"] for r in recs if r.get("decode_tok_s")]
        tt = [r["ttft_s"] for r in recs if r.get("ttft_s") is not None]
        pw = [r["power_avg_w"] for r in recs if r.get("power_avg_w")]
        pm = [r["power_max_w"] for r in recs if r.get("power_max_w")]
        tm = [r["temp_max_c"] for r in recs if r.get("temp_max_c")]
        cg = [r["clk_g_max_mhz"] for r in recs if r.get("clk_g_max_mhz")]
        oj = [r["out_tok_per_j"] for r in recs if r.get("out_tok_per_j")]
        aj = [r["all_tok_per_j"] for r in recs if r.get("all_tok_per_j")]
        print(f"{mode:>5} {size:>6} {len(recs):>2} {avg(pf):>8} {avg(dec):>8} {avg(tt):>9} {avg(pw):>8} {avg(pm):>8} {avg(tm):>6} {avg(cg):>6} {avg(oj):>9} {avg(aj):>9}")

if __name__ == "__main__":
    main()