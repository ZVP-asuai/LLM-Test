#!/usr/bin/env python3
# e2-probes.py — детерминированные пробы temp 0 для сравнения FLASH_PAR=pp против tp (E2, closeout 08.12).
# Использование: python3 e2-probes.py <outfile.jsonl>
# Пробры одинаковы для обоих прогонов; сравнение — побитово по content и reasoning.
import json, sys, time, urllib.request

URL = "http://127.0.0.1:8080/v1"
MODEL = "qwen3.8-flash-next-qengine"
OUT = sys.argv[1] if len(sys.argv) > 1 else "/root/e1-3080x2/e2-probes.jsonl"
PROMPTS = [
    ("math", "/root/qe-lab/prompts/quality/q_reason_math.txt", 4096),
    ("logic", "/root/qe-lab/prompts/quality/q_reason_logic.txt", 4096),
    ("code", "/root/qe-lab/prompts/quality/q_code_python.txt", 4096),
    ("needle", "/root/qe-lab/prompts/quality/q_needle_context.txt", 2048),
]

with open(OUT, "w", encoding="utf-8") as f:
    for name, path, mt in PROMPTS:
        with open(path, encoding="utf-8") as pf:
            prompt = pf.read()
        payload = {"model": MODEL, "messages": [{"role": "user", "content": prompt}],
                   "max_tokens": mt, "temperature": 0.0, "stream": False}
        t0 = time.monotonic()
        req = urllib.request.Request(URL + "/chat/completions",
                                     data=json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=600) as r:
            resp = json.loads(r.read().decode("utf-8"))
        dt = time.monotonic() - t0
        ch = resp["choices"][0]
        msg = ch.get("message") or {}
        rec = {"name": name, "seconds": round(dt, 2), "usage": resp.get("usage"),
               "finish": ch.get("finish_reason"),
               "content": msg.get("content"), "reasoning": msg.get("reasoning_content")}
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        f.flush()
        print(name, "ok", round(dt, 1), "s", "finish=" + str(rec["finish"]), flush=True)
print("E2_PROBES_DONE " + OUT)
