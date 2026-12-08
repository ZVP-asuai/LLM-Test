#!/usr/bin/env python3
# kvq.py — один quality-проб (ru grammar, 1024) в указанный API; для D3 KV q4_0 A/B.
# Печатает JSON-запись в stdout, ответ пишет в d3/answer-ru.txt.
import json, sys, time, urllib.request

API = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8082"
PROMPT = open("/root/q-strata/q_ru_grammar.txt", encoding="utf-8").read()
body = {"model": "qwen3.8", "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": 1024, "temperature": 0.0, "stream": True,
        "stream_options": {"include_usage": True}}
req = urllib.request.Request(API + "/v1/chat/completions", data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json"})
t0 = time.time(); first = None; fv = None; finish = None; usage = None
content = []; reasoning = []
with urllib.request.urlopen(req, timeout=600) as r:
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        d = line[5:].strip()
        if d == "[DONE]":
            break
        try:
            ch = json.loads(d)
        except Exception:
            continue
        if ch.get("usage"):
            usage = ch["usage"]
        for c in ch.get("choices", []):
            dl = c.get("delta") or {}
            cc = dl.get("content"); rc = dl.get("reasoning_content") or dl.get("reasoning")
            if cc or rc:
                now = time.time()
                if first is None:
                    first = now
                if cc:
                    if fv is None:
                        fv = now
                    content.append(cc)
                if rc:
                    reasoning.append(rc)
            if c.get("finish_reason"):
                finish = c["finish_reason"]
text = "".join(content); rtext = "".join(reasoning)
rec = {"tag": "D3-ru", "api": API,
       "prompt_tokens": (usage or {}).get("prompt_tokens"),
       "completion_tokens": (usage or {}).get("completion_tokens"),
       "ttft_s": round(first - t0, 2) if first else None,
       "first_visible_s": round(fv - t0, 2) if fv else None,
       "finish_reason": finish,
       "visible_chars": len(text), "reasoning_chars": len(rtext),
       "total_s": round(time.time() - t0, 2)}
print(json.dumps(rec, ensure_ascii=False))
with open("/root/strata-phase2-20261208/d3/answer-ru.txt", "w", encoding="utf-8") as f:
    f.write("=== VISIBLE ===\n" + text + "\n\n=== REASONING ===\n" + rtext)