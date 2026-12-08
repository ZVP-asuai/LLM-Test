#!/usr/bin/env python3
# needle255.py — повтор needle_255k на физическом максимуме бюджета (690 токенов).
# Тот же промпт и те же факты, что в stageC.py; изменён ТОЛЬКО max_tokens (600 -> 690):
# prompt 261452 + 690 = 262142 <= 262144. Результат: stageC/needle255-retry.json
# + answers/needle_255k-retry.txt. Вердикт по тем же критериям (3 кодовых слова + сумма).
import json, sys, time, urllib.request
from urllib.error import HTTPError

API = "http://127.0.0.1:8080/v1/chat/completions"
OUT = "/root/strata-phase2-20261208/stageC"

FACTS = [("ALPHA", "GH-8317-VB", 8317), ("BETA", "WD-4026-KL", 4026), ("GAMMA", "SX-1568-JM", 1568)]

def build_needle(ctx):
    doc = open(f"/root/qe-lab/prompts/fill_{ctx}.txt", encoding="utf-8").read()
    facts = FACTS
    total = sum(f[2] for f in facts)
    n = len(doc)
    positions = [int(n * 0.02), int(n * 0.50), int(n * 0.98)]
    parts = []; prev = 0
    for i, pos in enumerate(positions):
        parts.append(doc[prev:pos])
        name, code, num = facts[i]
        parts.append(f"\n[CALIBRATION-{ctx.upper()}] Control note {i + 1}: channel {name}, "
                     f"codeword {code}, numeric part {num}. Official control record.\n")
        prev = pos
    parts.append(doc[prev:])
    doc2 = "".join(parts)
    q = (f"В документе три официальные заметки [CALIBRATION-{ctx.upper()}] про каналы ALPHA, BETA, GAMMA "
         f"(в начале, середине и конце). Перечисли все три кодовых слова точно символ в символ и вычисли "
         f"сумму их числовых частей. Не выдумывай: если заметок нет в тексте — так и скажи. "
         f"Заверши строкой вида: ОТВЕТ: <кодовое слово ALPHA>, <кодовое слово BETA>, "
         f"<кодовое слово GAMMA>, <сумма>.")
    prompt = f"nonce-needle-{ctx}-{time.time_ns()}\n" + doc2 + "\n\n" + q
    return prompt, [f[1] for f in facts], str(total)

MT = int(sys.argv[1]) if len(sys.argv) > 1 else 640
prompt, codes, total = build_needle("255k")
body = {"model": "qwen3.8", "messages": [{"role": "user", "content": prompt}],
        "max_tokens": MT, "temperature": 0.0, "stream": True,
        "stream_options": {"include_usage": True}}
req = urllib.request.Request(API, data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json"})
t0 = time.time(); first = None; fv = None; finish = None; usage = None
content = []; reasoning = []
try:
    resp_ctx = urllib.request.urlopen(req, timeout=900)
except HTTPError as e:
    print(json.dumps({"tag": "needle_255k-retry", "max_tokens": MT, "http_error": e.code,
                      "body": e.read().decode("utf-8", "replace")[:400]}, ensure_ascii=False))
    raise SystemExit(1)
with resp_ctx as r:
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
found = [c for c in codes if c in text]
rec = {"tag": "needle_255k-retry", "max_tokens": MT,
       "prompt_tokens": (usage or {}).get("prompt_tokens"),
       "completion_tokens": (usage or {}).get("completion_tokens"),
       "ttft_s": round(first - t0, 2) if first else None,
       "first_visible_s": round(fv - t0, 2) if fv else None,
       "finish_reason": finish, "visible_chars": len(text),
       "reasoning_chars": len(rtext), "total_s": round(time.time() - t0, 2),
       "needle_check": {"codes_found": f"{len(found)}/3", "sum_expected": total,
                        "sum_present": total in text,
                        "verdict": "PASS" if len(found) == 3 and total in text else "FAIL"}}
print(json.dumps(rec, ensure_ascii=False))
with open(f"{OUT}/needle255-retry.json", "w", encoding="utf-8") as f:
    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
with open(f"{OUT}/answers/needle_255k-retry.txt", "w", encoding="utf-8") as f:
    f.write("=== VISIBLE ===\n" + text + "\n\n=== REASONING ===\n" + rtext)