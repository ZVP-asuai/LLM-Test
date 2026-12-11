#!/usr/bin/env python3
"""conc_test.py — масштаб параллельных запросов (агентов) на QEngine 2x3080.
K конкурентных streaming chat-completions; на каждый: TTFT, decode tok/s, completion_tokens;
агрегат = сумма completion_tokens / wall-time всей пачки. Уникальные промпты (нет prefix-cache).
Запуск: python3 conc_test.py [K_list] [target_tokens] [max_tokens] [reps]
По умолчанию: K=1,2,3; prompt ~3000 tok; max_tokens 256; reps 3."""
import json, sys, time, random, string, statistics
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

URL = "http://127.0.0.1:8085/v1/chat/completions"
VOCAB = ["agent","query","context","token","model","response","buffer","stream","latent",
         "expert","layer","attention","decode","prefill","vector","cache","router","tool",
         "plan","step","state","memory","weight","batch","sequence","kernel","thread","node"]

def make_prompt(target_tokens, seed):
    rnd = random.Random(seed)
    nid = "".join(rnd.choices(string.ascii_lowercase + string.digits, k=16))
    parts = ["%s " % nid]
    for _ in range(target_tokens):
        parts.append(rnd.choice(VOCAB) + " ")
    return "".join(parts)

def stream_request(prompt, max_tokens):
    payload = {"messages":[{"role":"user","content":prompt}], "max_tokens":max_tokens,
               "temperature":0, "stream":True, "stream_options":{"include_usage":True}}
    data = json.dumps(payload).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type":"application/json"})
    t0 = time.time(); ttft=None; chunks=0; usage=None; t_last=None
    with urllib.request.urlopen(req, timeout=600) as r:
        for raw in r:
            line = raw.decode("utf-8","replace").strip()
            if not line.startswith("data:"): continue
            pl = line[5:].strip()
            if pl == "[DONE]": break
            try: obj = json.loads(pl)
            except Exception: continue
            if obj.get("usage"): usage = obj["usage"]
            for ch in obj.get("choices", []) or []:
                d = ch.get("delta", {}) or {}
                if d.get("content"):
                    now = time.time()
                    if ttft is None: ttft = now - t0
                    chunks += 1; t_last = now
    total = time.time() - t0
    comp = (usage or {}).get("completion_tokens") or chunks
    dec_s = (t_last - (t0 + ttft)) if (t_last and ttft is not None) else None
    return {"ttft":ttft, "chunks":chunks, "comp":comp, "dec_s":dec_s, "total":total,
            "tok_s": (comp/dec_s) if dec_s else None}

def main():
    Ks = [int(x) for x in (sys.argv[1].split(",") if len(sys.argv)>1 else ["1","2","3"])]
    tgt = int(sys.argv[2]) if len(sys.argv)>2 else 3000
    mx  = int(sys.argv[3]) if len(sys.argv)>3 else 256
    reps= int(sys.argv[4]) if len(sys.argv)>4 else 3
    print(f"conc_test: Ks={Ks} prompt~{tgt}tok max_tokens={mx} reps={reps}")
    # warm the engine with one throwaway request
    try: stream_request(make_prompt(64, 999), 8)
    except Exception as e: print("warm err", e)
    for K in Ks:
        per_ttft=[]; per_e2e=[]; per_comp=[]; per_total=[]; agg=[]
        for rep in range(reps):
            prompts = [make_prompt(tgt, 1000 + rep*K + i) for i in range(K)]
            t0 = time.time()
            with ThreadPoolExecutor(max_workers=K) as ex:
                futs = [ex.submit(stream_request, p, mx) for p in prompts]
                res = [f.result() for f in as_completed(futs)]
            wall = time.time() - t0
            tot_comp = sum(r["comp"] for r in res)
            agg.append(tot_comp/wall)
            for r in res:
                if r["ttft"] is not None: per_ttft.append(r["ttft"])
                per_e2e.append(r["comp"]/r["total"])       # end-to-end tok/s (what an agent experiences)
                per_comp.append(r["comp"]); per_total.append(r["total"])
        print(f"K={K}: per-agent end-to-end {statistics.median(per_e2e):.1f} tok/s "
              f"(min {min(per_e2e):.1f} max {max(per_e2e):.1f}) | TTFT {statistics.median(per_ttft):.2f}s | "
              f"req wall {statistics.median(per_total):.2f}s | completion ~{statistics.median(per_comp):.0f} | "
              f"AGGREGATE {statistics.median(agg):.1f} tok/s ({K} reqs)")
    print("=== done ===")

if __name__ == "__main__":
    main()