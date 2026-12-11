#!/usr/bin/env python3
"""debug_conc.py — сырой тайминг одного streaming-запроса: межчанковые зазоры, usage vs chunks."""
import json, time, urllib.request
URL = "http://127.0.0.1:8085/v1/chat/completions"
prompt = "Debug session a1b2c3d4e5. " + ("agent query context token model response buffer stream latent expert " * 200)
payload = {"messages":[{"role":"user","content":prompt}],"max_tokens":256,"temperature":0,
           "stream":True,"stream_options":{"include_usage":True}}
data = json.dumps(payload).encode()
req = urllib.request.Request(URL, data=data, headers={"Content-Type":"application/json"})
t0=time.time(); ttft=None; chunks=0; usage=None; gaps=[]; prev=None; samples=[]
with urllib.request.urlopen(req, timeout=600) as r:
    for raw in r:
        line=raw.decode("utf-8","replace").strip()
        if not line.startswith("data:"): continue
        pl=line[5:].strip()
        if pl=="[DONE]": break
        try: obj=json.loads(pl)
        except Exception: continue
        if obj.get("usage"): usage=obj["usage"]
        for ch in obj.get("choices",[]) or []:
            d=ch.get("delta",{}) or {}
            if d.get("content"):
                now=time.time()
                if ttft is None: ttft=now-t0
                if prev is not None: gaps.append(now-prev)
                prev=now; chunks+=1
                if chunks<=5 or chunks%50==0: samples.append((chunks, round(now-t0,3), repr(d.get("content"))[:30]))
total=time.time()-t0
print(f"ttft={ttft:.3f}s chunks={chunks} usage={usage} total={total:.3f}s")
print(f"dec_s(last-first)={ (prev-(t0+ttft)):.3f}s  -> tok/s={chunks/(prev-(t0+ttft)):.0f}")
if gaps:
    import statistics
    print(f"gaps: n={len(gaps)} median={statistics.median(gaps)*1000:.2f}ms mean={statistics.mean(gaps)*1000:.2f}ms max={max(gaps)*1000:.2f}ms")
print("first/selected chunks (idx, rel_time_s, content):")
for s in samples: print("  ", s)