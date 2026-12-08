#!/usr/bin/env python3
# parN.py — N одновременных запросов с корректной интервальной агрегацией (исправление методики).
# На каждый запрос: t_send, TTFT (первый токен), первый видимый, начало/конец генерации, токены, finish, длительность.
# Агрегация: sum(completion) / (max(gen_last) - min(gen_start)) — окно генерации системы;
# пересечение интервалов генерации; НЕ сумма индивидуальных tok/s.
# usage: parN.py <N> <tag> <prompt_file> <max_tokens> <out.jsonl> <api> [model]
import json, os, sys, time, threading, urllib.request

N = int(sys.argv[1]); TAG = sys.argv[2]; PF = sys.argv[3]; MT = int(sys.argv[4])
OUT = sys.argv[5]; API = sys.argv[6]; MODEL = sys.argv[7] if len(sys.argv) > 7 else "qwen3.8"
base_prompt = open(PF, encoding="utf-8").read()
results = [None] * N
lock = threading.Lock()

def worker(i):
    prompt = base_prompt if os.environ.get("NONCE") == "0" else f"nonce-{TAG}-r{i}-{time.time_ns()}\n" + base_prompt
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": MT, "temperature": 0.0, "stream": True,
            "stream_options": {"include_usage": True}}
    req = urllib.request.Request(API + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t_send = time.time()
    r = {"tag": TAG, "req": i, "t_send_rel": None, "ttft_s": None, "first_visible_s": None,
         "gen_start_rel": None, "gen_last_rel": None, "end_rel": None,
         "prompt_tokens": None, "completion_tokens": None, "finish_reason": None,
         "reasoning_chars": 0, "content_chars": 0, "error": None}
    try:
        with urllib.request.urlopen(req, timeout=1800) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"): continue
                d = line[5:].strip()
                if d == "[DONE]": break
                try: ch = json.loads(d)
                except Exception: continue
                if ch.get("usage"):
                    u = ch["usage"]
                    if u.get("prompt_tokens") is not None: r["prompt_tokens"] = u["prompt_tokens"]
                    if u.get("completion_tokens") is not None: r["completion_tokens"] = u["completion_tokens"]
                for c in ch.get("choices", []):
                    dl = c.get("delta") or {}
                    cc = dl.get("content"); rc = dl.get("reasoning_content") or dl.get("reasoning")
                    if cc or rc:
                        now = time.time()
                        if r["gen_start_rel"] is None:
                            r["gen_start_rel"] = now - t_send
                            r["ttft_s"] = r["gen_start_rel"]
                        r["gen_last_rel"] = now - t_send
                        if cc:
                            r["content_chars"] += len(cc)
                            if r["first_visible_s"] is None: r["first_visible_s"] = now - t_send
                        if rc: r["reasoning_chars"] += len(rc)
                    if c.get("finish_reason"): r["finish_reason"] = c["finish_reason"]
    except Exception as e:
        r["error"] = str(e)[:200]
    r["end_rel"] = time.time() - t_send
    r["t_send_rel"] = 0.0
    results[i] = r

t0 = time.time()
ths = [threading.Thread(target=worker, args=(i,)) for i in range(N)]
[t.start() for t in ths]; [t.join() for t in ths]
wall = time.time() - t0

recs = [r for r in results if r]
starts = [r["gen_start_rel"] for r in recs if r["gen_start_rel"] is not None]
lasts = [r["gen_last_rel"] for r in recs if r["gen_last_rel"] is not None]
toks = [r["completion_tokens"] or 0 for r in recs]
summary = {"tag": TAG, "n": N, "wall_s": round(wall, 3),
           "queue_s": round(max(r["end_rel"] for r in recs) - min(r["t_send_rel"] for r in recs), 3),
           "gen_window_s": round(max(lasts) - min(starts), 3) if starts else None,
           "agg_decode_correct_tok_s": round(sum(toks) / (max(lasts) - min(starts)), 1) if starts and max(lasts) > min(starts) else None,
           "agg_sum_of_rates_FORBIDDEN": round(sum((r["completion_tokens"] or 0) / max(r["gen_last_rel"] - r["gen_start_rel"], 0.001) for r in recs), 1),
           "total_tokens": sum(toks),
           "overlap_s": round(sum(min(a2, b2) - max(a1, b1) for a1, a2, b1, b2 in
                [(r["gen_start_rel"], r["gen_last_rel"], s["gen_start_rel"], s["gen_last_rel"])
                 for i, r in enumerate(recs) for s in recs[i+1:] if r.get("gen_start_rel") is not None and s.get("gen_start_rel") is not None]), 3) if len(recs) > 1 else 0.0,
           "ttfts_s": [round(r["ttft_s"], 2) if r["ttft_s"] else None for r in recs],
           "finishes": [r["finish_reason"] for r in recs],
           "per_req_decode": [round((r["completion_tokens"] or 0) / max(r["gen_last_rel"] - r["gen_start_rel"], 0.001), 1) for r in recs],
           "errors": [r["error"] for r in recs if r["error"]]}
with open(OUT, "a", encoding="utf-8") as f:
    for r in recs: f.write(json.dumps(r, ensure_ascii=False) + "\n")
    f.write(json.dumps({"summary": summary}, ensure_ascii=False) + "\n")
print(json.dumps(summary, ensure_ascii=False))
