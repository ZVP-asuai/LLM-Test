#!/usr/bin/env python3
# stageQ5n.py <port> <out_dir> <ctx>[,<ctx>...] — только needle-проверки дальней памяти из батареи stageQ5
# (те же факты, та же вставка 2/50/98 %, тот же лимит: 255k -> 600 ток., иначе 1024). Выход: <out_dir>/qualityQ.jsonl,
# ответы в <out_dir>/answers/needle_<ctx>.txt. Отдельный скрипт нужен, чтобы не повторять всю батарею.
import json, time, os, sys, urllib.request
PORT = sys.argv[1]; OUT = sys.argv[2]; CTXS = sys.argv[3].split(',')
API = f"http://127.0.0.1:{PORT}/v1/chat/completions"
os.makedirs(OUT + "/answers", exist_ok=True)
FACTS = {
    "64k":  [("ALPHA", "ZK-7492-QX", 7492), ("BETA", "QM-3158-RB", 3158), ("GAMMA", "TV-9041-HN", 9041)],
    "128k": [("ALPHA", "QX-5174-RN", 5174), ("BETA", "KT-2038-VD", 2038), ("GAMMA", "ZM-8642-PJ", 8642)],
    "192k": [("ALPHA", "PL-2846-WD", 2846), ("BETA", "RK-5173-FT", 5173), ("GAMMA", "NM-6295-ZC", 6295)],
    "255k": [("ALPHA", "GH-8317-VB", 8317), ("BETA", "WD-4026-KL", 4026), ("GAMMA", "SX-1568-JM", 1568)],
}
def build_needle(ctx):
    doc = open(f"/root/qe-lab/prompts/fill_{ctx}.txt", encoding="utf-8").read()
    facts = FACTS[ctx]; total = sum(f[2] for f in facts); n = len(doc)
    positions = [int(n * 0.02), int(n * 0.50), int(n * 0.98)]
    parts = []; prev = 0
    for i, pos in enumerate(positions):
        parts.append(doc[prev:pos]); name, code, num = facts[i]
        parts.append(f"\n[CALIBRATION-{ctx.upper()}] Control note {i + 1}: channel {name}, "
                     f"codeword {code}, numeric part {num}. Official control record.\n")
        prev = pos
    parts.append(doc[prev:])
    q = (f"В документе три официальные заметки [CALIBRATION-{ctx.upper()}] про каналы ALPHA, BETA, GAMMA "
         f"(в начале, середине и конце). Перечисли все три кодовых слова точно символ в символ и вычисли "
         f"сумму их числовых частей. Не выдумывай: если заметок нет в тексте — так и скажи. "
         f"Заверши строкой вида: ОТВЕТ: <кодовое слово ALPHA>, <кодовое слово BETA>, "
         f"<кодовое слово GAMMA>, <сумма>.")
    return f"nonce-needle-{ctx}-{time.time_ns()}\n" + "".join(parts) + "\n\n" + q, [f[1] for f in facts], str(total)
def probe(tag, messages, max_tokens):
    body = {"model": "qwen3.8", "messages": messages, "max_tokens": max_tokens,
            "temperature": 0.0, "stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time(); first = None; fv = None; finish = None; usage = None; content = []; reasoning = []
    with urllib.request.urlopen(req, timeout=900) as r:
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
    total = time.time() - t0; text = "".join(content); rtext = "".join(reasoning)
    rec = {"tag": tag, "max_tokens": max_tokens,
           "prompt_tokens": (usage or {}).get("prompt_tokens"),
           "completion_tokens": (usage or {}).get("completion_tokens"),
           "ttft_s": round(first - t0, 2) if first else None,
           "first_visible_s": round(fv - t0, 2) if fv else None,
           "finish_reason": finish, "visible_chars": len(text), "reasoning_chars": len(rtext),
           "total_s": round(total, 2)}
    with open(f"{OUT}/answers/{tag}.txt", "w", encoding="utf-8") as f:
        f.write("=== VISIBLE ===\n" + text + "\n\n=== REASONING ===\n" + rtext)
    return rec, text
recs = []
for ctx in CTXS:
    prompt, codes, total = build_needle(ctx)
    try:
        rec, text = probe(f"needle_{ctx}", [{"role": "user", "content": prompt}], 600 if ctx == "255k" else 1024)
        found = [c for c in codes if c in text]
        rec["needle_check"] = {"codes_found": f"{len(found)}/3", "sum_expected": total, "sum_present": total in text,
                               "verdict": "PASS" if len(found) == 3 and total in text else "FAIL"}
    except Exception as e:
        rec = {"tag": f"needle_{ctx}", "error": str(e)[:250]}
    recs.append(rec); print(json.dumps(rec, ensure_ascii=False), flush=True)
with open(f"{OUT}/qualityQ.jsonl", "w", encoding="utf-8") as f:
    for r in recs:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print("STAGE_Q5N_DONE", flush=True)
