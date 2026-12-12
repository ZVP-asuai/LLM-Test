#!/usr/bin/env python3 -I
# dialog3.py — ТЗ №3 Этап C: одинаковый трёхходовой диалог с документом ~32K в первом ходе.
# Использование: dialog3.py <URL> <cache:true|false> <answers_prefix> <key.json> [NS32]
# Ход 1: документ NS32 + факты + новый код активации. Ход 2: уточнение по игле середины.
# Ход 3: вспомнить код активации + вычисление (число 1-й иглы + 58).
import json, re, sys, time, urllib.request

url, cache, outp, keyf = sys.argv[1], sys.argv[2] == "true", sys.argv[3], sys.argv[4]
size = sys.argv[5] if len(sys.argv) > 5 else "NS32"
key = json.load(open(keyf, encoding="utf-8"))[size]
doc = open(f"/opt/ct128-lab/tz3/docs/prompt-{size}.txt", encoding="utf-8").read()
code_act = "К-АКТ-7734"
first_num = int(re.search(r"К-(\d{4})-", key["values"][0]).group(1))
target_sum = first_num + 58

hist = []
def turn(user):
    hist.append({"role": "user", "content": user})
    body = {"messages": hist, "max_tokens": 2048, "temperature": 0,
            "cache_prompt": cache, "stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    t0 = time.time(); ttft = None; text = []; usage = None; timings = None
    with urllib.request.urlopen(req, timeout=1800) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            try: obj = json.loads(line[6:])
            except Exception: continue
            if isinstance(obj.get("usage"), dict): usage = obj["usage"]
            if isinstance(obj.get("timings"), dict): timings = obj["timings"]
            for ch in (obj.get("choices") or []):
                d = ch.get("delta") or {}
                piece = d.get("content")
                if piece:
                    if ttft is None: ttft = time.time() - t0
                    text.append(piece)
                if d.get("reasoning_content") and ttft is None:
                    ttft = time.time() - t0
    a = "".join(text)
    hist.append({"role": "assistant", "content": a})
    return {"ttft_s": round(ttft, 2) if ttft is not None else None,
            "wall_s": round(time.time() - t0, 2),
            "prompt_n": (usage or {}).get("prompt_tokens") or (timings or {}).get("prompt_n"),
            "cache_n": (timings or {}).get("cache_n"), "gen_n": (usage or {}).get("completion_tokens"),
            "answer_tail": a[-400:], "answer": a}

t1 = turn(doc + f"\n\nДополнительно запомни: код активации сессии = {code_act}. Повтори код активации и контрольные значения трёх инцидентов.")
t2 = turn("Уточни: какое контрольное значение параметра у инцидента из СЕРЕДИНЫ документа? Одна строка.")
t3 = turn(f"Вспомни код активации сессии и вычисли: возьми число из контрольного значения ПЕРВОГО инцидента "
          f"(четырёхзначное) и прибавь к нему 58. Назови код и итоговое число.")
full = (t1["answer"] + t2["answer"] + t3["answer"])
norm = full.replace("\u2011", "-")
facts_ok = (code_act in norm) and (str(target_sum) in norm)
out = {"turns": {"t1": {k: t1[k] for k in ("ttft_s", "wall_s", "prompt_n", "cache_n", "gen_n", "answer_tail")},
                 "t2": {k: t2[k] for k in ("ttft_s", "wall_s", "prompt_n", "cache_n", "gen_n", "answer_tail")},
                 "t3": {k: t3[k] for k in ("ttft_s", "wall_s", "prompt_n", "cache_n", "gen_n", "answer_tail")}},
       "facts_ok": facts_ok, "code_act": code_act, "expected_sum": target_sum}
if outp != "-":
    open(outp + ".answer.txt", "w", encoding="utf-8").write(
        "\n===T1===\n" + t1["answer"] + "\n===T2===\n" + t2["answer"] + "\n===T3===\n" + t3["answer"])
print(json.dumps(out, ensure_ascii=False))
