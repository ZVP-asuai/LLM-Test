import json
recs = {}
for l in open("/root/q4lab/results/runs.jsonl"):
    try:
        r = json.loads(l)
    except Exception:
        continue
    s = r.get("sweep")
    if s in ("qbase512", "qakfv2") and r.get("kind") == "quality":
        recs.setdefault(s, {})[r.get("tag")] = r
base = recs.get("qbase512", {})
new = recs.get("qakfv2", {})
print("base tags:", sorted(base))
print("new  tags:", sorted(new))
for tag in sorted(set(base) | set(new)):
    b = base.get(tag)
    n = new.get(tag)
    if not b or not n:
        print(tag, "MISSING in", "base" if not b else "new")
        continue
    bf = set((b.get("quality") or {}).get("found") or [])
    nf = set((n.get("quality") or {}).get("found") or [])
    par = "FOUND_PARITY" if bf == nf else ("FOUND_DIFF" if bf or nf else "empty")
    print("---", tag)
    print("  finish base/new:", b.get("finish"), "/", n.get("finish"))
    print("  completion base/new:", b.get("completion_tokens"), "/", n.get("completion_tokens"))
    print("  reasoning_len base/new:", b.get("reasoning_len"), "/", n.get("reasoning_len"))
    print("  text_md5 base/new:", (b.get("text_md5") or "")[:8], "/", (n.get("text_md5") or "")[:8])
    print("  quality:", par, "| base found:", sorted(bf), "| new found:", sorted(nf))
    print("  cjk base/new:", (b.get("quality") or {}).get("cjk"), "/", (n.get("quality") or {}).get("cjk"))
print("QCOMPARE_DONE")
