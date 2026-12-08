#!/usr/bin/env python3
# stageC.py — Фаза 3, Stage C: батарея качества 8 пунктов (бюджет 4096 для ранее обрезанных)
# + needle-тесты 64K/192K/255K: уникальные контрольные факты в начале/середине/конце,
# извлечение фактов + сумма + проверка на выдумку. Код: изолированный запуск
# python3 -I в отдельной директории + assert-harness. Выход: stageC/qualityC.jsonl.
import json, time, base64, io, os, re, subprocess, urllib.request

API = "http://127.0.0.1:8080/v1/chat/completions"
OUT = "/root/strata-phase2-20261208/stageC"
os.makedirs(OUT + "/answers", exist_ok=True)
os.makedirs(OUT + "/iso", exist_ok=True)

def post(body, timeout=900):
    req = urllib.request.Request(API, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)

def probe(tag, messages, max_tokens):
    body = {"model": "qwen3.8", "messages": messages, "max_tokens": max_tokens,
            "temperature": 0.0, "stream": True, "stream_options": {"include_usage": True}}
    t0 = time.time(); first = None; fv = None; finish = None; usage = None
    content = []; reasoning = []
    with post(body) as r:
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
    total = time.time() - t0
    text = "".join(content); rtext = "".join(reasoning)
    rec = {"tag": tag, "max_tokens": max_tokens,
           "prompt_tokens": (usage or {}).get("prompt_tokens"),
           "completion_tokens": (usage or {}).get("completion_tokens"),
           "ttft_s": round(first - t0, 2) if first else None,
           "first_visible_s": round(fv - t0, 2) if fv else None,
           "finish_reason": finish,
           "visible_chars": len(text), "reasoning_chars": len(rtext),
           "total_s": round(total, 2)}
    with open(f"{OUT}/answers/{tag}.txt", "w", encoding="utf-8") as f:
        f.write("=== VISIBLE ===\n" + text + "\n\n=== REASONING ===\n" + rtext)
    return rec, text

# ---- изолированная проверка кода (python3 -I, отдельная директория на пункт) ----

def extract_code(text, func):
    """Последний fenced-блок с нужной функцией (исправленная версия обычно последняя)."""
    blocks = re.findall(r"```python\n(.*?)```", text, re.S)
    cand = [b for b in blocks if f"def {func}" in b]
    if cand:
        return cand[-1]
    if f"def {func}" in text:
        i = text.index(f"def {func}")
        return text[i:]
    return None

def run_isolated(tag, src, harness_tpl, ok_marker):
    d = f"{OUT}/iso/{tag}"
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/model_code.py", "w", encoding="utf-8") as f:
        f.write(src)
    with open(f"{d}/test_harness.py", "w", encoding="utf-8") as f:
        f.write(harness_tpl % d)
    try:
        p = subprocess.run(["python3", "-I", f"{d}/test_harness.py"],
                           capture_output=True, text=True, timeout=60, cwd=d)
        return {"tag": tag, "code_check": "PASS" if ok_marker in p.stdout else "FAIL",
                "stdout": p.stdout.strip()[-250:], "stderr": p.stderr.strip()[-300:]}
    except Exception as e:
        return {"tag": tag, "code_check": "ERROR", "stderr": str(e)[:200]}

# merge_intervals: строгие assert для однозначных случаев; нулевая длина и
# перевёрнутый интервал — допустимые варианты (промпт их не оговаривает).
MERGE_HARNESS = (
    "import sys\n"
    "sys.path.insert(0, %r)\n"
    "from model_code import merge_intervals\n"
    "assert merge_intervals([]) == []\n"
    "assert merge_intervals([(1, 3), (2, 4), (5, 7)]) == [(1, 4), (5, 7)]\n"
    "assert merge_intervals([(2, 3), (1, 2)]) == [(1, 3)]\n"
    "assert merge_intervals([(1, 9), (2, 3)]) == [(1, 9)]\n"
    "assert merge_intervals([(1, 2), (3, 4), (5, 6)]) == [(1, 2), (3, 4), (5, 6)]\n"
    "assert merge_intervals([(1, 2), (2, 3), (3, 4)]) == [(1, 4)]\n"
    "assert merge_intervals([(5, 5)]) in ([(5, 5)], [])\n"
    "assert merge_intervals([(3, 1)]) in ([(1, 3)], [(3, 1)])\n"
    "assert merge_intervals([(0, 0), (0, 0)]) in ([(0, 0)], [])\n"
    "print('HARNESS_9_OK')\n"
)

# find_first_duplicate: промпт сам допускает две трактовки (значение 2 / позиция 3),
# поэтому проверяем попадание в допустимое множество + None при отсутствии дублей.
DEBUG_HARNESS = (
    "import sys\n"
    "sys.path.insert(0, %r)\n"
    "from model_code import find_first_duplicate\n"
    "assert find_first_duplicate([1, 2, 3, 2, 4]) in (2, 3)\n"
    "assert find_first_duplicate([1, 2, 3, 4, 2]) in (2, 4)\n"
    "assert find_first_duplicate([]) is None\n"
    "assert find_first_duplicate([1, 2, 3]) is None\n"
    "assert find_first_duplicate([9, 9]) in (1, 9)\n"
    "print('DEBUG_HARNESS_OK')\n"
)

# ---- needle-факты (уникальные на каждый контекст, чтобы не互相 «подтащить») ----

FACTS = {
    "64k":  [("ALPHA", "ZK-7492-QX", 7492), ("BETA", "QM-3158-RB", 3158), ("GAMMA", "TV-9041-HN", 9041)],
    "192k": [("ALPHA", "PL-2846-WD", 2846), ("BETA", "RK-5173-FT", 5173), ("GAMMA", "NM-6295-ZC", 6295)],
    "255k": [("ALPHA", "GH-8317-VB", 8317), ("BETA", "WD-4026-KL", 4026), ("GAMMA", "SX-1568-JM", 1568)],
}

def build_needle(ctx):
    doc = open(f"/root/qe-lab/prompts/fill_{ctx}.txt", encoding="utf-8").read()
    facts = FACTS[ctx]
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

def main():
    recs = []
    # 1. Шесть текстовых пунктов (C_debug/C_tech — бюджет 4096, ранее обрезались)
    pmap = {"C_ru": "q_ru_grammar", "C_logic": "q_reason_logic", "C_math": "q_reason_math",
            "C_code": "q_code_python", "C_debug": "q_code_debug", "C_tech": "q_tech_kv"}
    for tag in ["C_ru", "C_logic", "C_math", "C_code", "C_debug", "C_tech"]:
        mt = 4096 if tag in ("C_debug", "C_tech") else 1024
        prompt = open(f"/root/q-strata/{pmap[tag]}.txt", encoding="utf-8").read()
        try:
            rec, text = probe(tag, [{"role": "user", "content": prompt}], mt)
            if tag == "C_code":
                src = extract_code(text, "merge_intervals")
                rec["code_check"] = (run_isolated(tag, src, MERGE_HARNESS, "HARNESS_9_OK")
                                     if src else {"tag": tag, "code_check": "NO_CODE_BLOCK"})
            elif tag == "C_debug":
                src = extract_code(text, "find_first_duplicate")
                rec["code_check"] = (run_isolated(tag, src, DEBUG_HARNESS, "DEBUG_HARNESS_OK")
                                     if src else {"tag": tag, "code_check": "NO_CODE_BLOCK"})
        except Exception as e:
            rec = {"tag": tag, "error": str(e)[:250]}
        recs.append(rec)
        print(json.dumps(rec, ensure_ascii=False), flush=True)
    # 2. Vision (та же картинка, что в фазе 2: красный круг слева, синий квадрат справа)
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (512, 512), "white")
        dr = ImageDraw.Draw(img)
        dr.ellipse([60, 180, 220, 340], fill="red")
        dr.rectangle([300, 180, 460, 340], fill="blue")
        buf = io.BytesIO(); img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode()
        msg = [{"role": "user", "content": [
            {"type": "text", "text": "Опиши, какие фигуры и какого цвета расположены на этой картинке и где (слева/справа)."},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}]
        rec, _ = probe("C_vision", msg, 512)
    except Exception as e:
        rec = {"tag": "C_vision", "error": str(e)[:250]}
    recs.append(rec)
    print(json.dumps(rec, ensure_ascii=False), flush=True)
    # 3. Function Calling (non-stream, tools)
    try:
        body = {"model": "qwen3.8", "messages": [
                  {"role": "user", "content": "Какая погода в Санкт-Петербурге? Use the tool."}],
                "tools": [{"type": "function",
                           "function": {"name": "get_weather", "description": "Get current weather for a city",
                                        "parameters": {"type": "object",
                                                       "properties": {"city": {"type": "string"},
                                                                      "units": {"type": "string", "enum": ["celsius", "fahrenheit"]}},
                                                       "required": ["city"]}}}],
                "temperature": 0.0, "max_tokens": 256}
        t0 = time.time()
        with post(body) as r:
            resp = json.loads(r.read().decode("utf-8", "replace"))
        msg = resp.get("choices", [{}])[0].get("message", {})
        rec = {"tag": "C_fc", "tool_calls": msg.get("tool_calls"),
               "finish_reason": resp.get("choices", [{}])[0].get("finish_reason"),
               "total_s": round(time.time() - t0, 2)}
    except Exception as e:
        rec = {"tag": "C_fc", "error": str(e)[:250]}
    recs.append(rec)
    print(json.dumps(rec, ensure_ascii=False), flush=True)
    # 4. Needle-тесты: 64K / 192K / 255K
    for ctx in ["64k", "192k", "255k"]:
        prompt, codes, total = build_needle(ctx)
        mt = 600 if ctx == "255k" else 1024
        try:
            rec, text = probe(f"needle_{ctx}", [{"role": "user", "content": prompt}], mt)
            found = [c for c in codes if c in text]
            rec["needle_check"] = {"codes_found": f"{len(found)}/3", "sum_expected": total,
                                   "sum_present": total in text,
                                   "verdict": "PASS" if len(found) == 3 and total in text else "FAIL"}
        except Exception as e:
            rec = {"tag": f"needle_{ctx}", "error": str(e)[:250]}
        recs.append(rec)
        print(json.dumps(rec, ensure_ascii=False), flush=True)
    with open(f"{OUT}/qualityC.jsonl", "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("STAGE_C_DONE", flush=True)

main()