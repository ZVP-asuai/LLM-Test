import glob
import json

print("== RELEASE 173 ==")
for f, tag in (("release-173.json", "173"), ("release-174.json", "174")):
    d = json.load(open("/root/qefinal/" + f, encoding="utf-8"))
    for t in d["tests"]:
        if t["pass"] is not True:
            print(" %s %-36s %-5s %s" % (tag, t["name"], "FAIL" if t["pass"]
                                         is False else "-", t["note"][:130]))
    print(" %s passed=%s failed=%s" % (tag, d["passed"], d["failed"]))

print("== PARALLEL ==")
for f in sorted(glob.glob("/root/qefinal/par-*.json"),
                key=lambda x: (x.rsplit("-", 2)[0], int(x.rsplit("-", 1)[1][:-5]))):
    d = json.load(open(f, encoding="utf-8"))
    print(" %-10s c=%d agg=%s med_req=%s min_req=%s ttft_med=%s fin_ok=%s" % (
        d["engine"], d["conc"], d["agg_decode_tps"], d["median_req_decode_tps"],
        d["min_req_decode_tps"],
        sorted(r["ttft_s"] for r in d["requests"] if r["ttft_s"]
               )[len(d["requests"]) // 2] if d["requests"] else None,
        d["all_finished"]))

print("== VERIFY levels ==")
for f in ("verify2.json", "verify174.json"):
    v = json.load(open("/root/qefinal/" + f, encoding="utf-8"))
    ab = {k: (v["ab"][k].get("reasoning_tokens_est")
              if "error" not in v["ab"][k] else v["ab"][k]["error"])
          for k in v.get("ab", {})}
    print(" %s off=%s high=%s xhigh=%s | off_applied=%s xhigh_applied=%s cfg=%s" % (
        f, ab.get("off"), ab.get("high"), ab.get("xhigh"),
        v.get("off_applied"), v.get("xhigh_applied"), v.get("config_check")))

print("== WARM v2 ==")
for f in ("probe-warm512-v2.json", "probe-warm512-v2-174.json"):
    try:
        w = json.load(open("/root/qefinal/" + f, encoding="utf-8"))
    except FileNotFoundError:
        print(" %s MISSING" % f)
        continue
    print(" %s reuse=%s" % (f, w.get("kv_reuse_seen")))
    for t in w["turns"]:
        print("   t%d %-26s ttft=%6s total=%7s cached=%s" % (
            t["turn"], t.get("kind", "?"), t["ttft_s"], t["total_s"], t["cached"]))
