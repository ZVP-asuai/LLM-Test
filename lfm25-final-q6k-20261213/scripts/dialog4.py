#!/usr/bin/env python3 -I
# dialog4.py — ТЗ №4: трёхходовой диалог (документ ~32K в ходе 1) с РАЗДЕЛЬНЫМИ first_reasoning/first_content,
# finish_reason и nonempty по каждому ходу (уроки аудита ТЗ №3). Бюджет 4096.
# Использование: dialog4.py <URL> <cache:true|false> <answers_prefix> <key.json> [NS32]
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
    body = {"messages": hist, "max_tokens": 4096, "temperature": 0, "seed": 4242,
            "cache_prompt": cache, "stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    t0 = time.time(); tt_r = None; tt_c = None
    text = []; think = []; usage = {}; timings = {}; finish = None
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
                if ch.get("finish_reason"): finish = ch["finish_reason"]
                d = ch.get("delta") or {}
                if d.get("reasoning_content"):
                    if tt_r is None: tt_r = time.time() - t0
                    think.append(d["reasoning_content"])
                if d.get("content"):
                    if tt_c is None: tt_c = time.time() - t0
                    text.append(d["content"])
    a = "".join(text); th = "".join(think)
    hist.append({"role": "assistant", "content": a})
    return {"first_reasoning_s": round(tt_r, 2) if tt_r is not None else None,
            "first_content_s": round(tt_c, 2) if tt_c is not None else None,
            "wall_s": round(time.time() - t0, 2),
            "prompt_n": usage.get("prompt_tokens"), "cache_n": timings.get("cache_n"),
            "gen_n": usage.get("completion_tokens"), "finish": finish,
            "nonempty": len(a.strip()) > 0,
            "answer_tail": a[-300:], "answer": a, "think": th}

t1 = turn(doc + f"\n\nДополнительно запомни: код активации сессии = {code_act}. Повтори код активации и контрольные значения трёх инцидентов.")
t2 = turn("Уточни: какое контрольное значение параметра у инцидента из СЕРЕДИНЫ документа? Одна строка.")
t3 = turn(f"Вспомни код активации сессии и вычисли: возьми число из контрольного значения ПЕРВОГО инцидента "
          f"(четырёхзначное) и прибавь к нему 58. Назови код и итоговое число.")
full = (t1["answer"] + t2["answer"] + t3["answer"])
norm = full.replace("\u2011", "-")
facts_ok = (code_act in norm) and (str(target_sum) in norm)
out = {"turns": {t: {k: tv[k] for k in ("first_reasoning_s", "first_content_s", "wall_s",
                                        "prompt_n", "cache_n", "gen_n", "finish", "nonempty", "answer_tail")}
                 for t, tv in (("t1", t1), ("t2", t2), ("t3", t3))},
       "facts_ok": facts_ok, "code_act": code_act, "expected_sum": target_sum,
       "finish": [t1["finish"], t2["finish"], t3["finish"]]}
if outp != "-":
    open(outp + ".answer.txt", "w", encoding="utf-8").write(
        "\n===T1===\n" + t1["answer"] + "\n===T2===\n" + t2["answer"] + "\n===T3===\n" + t3["answer"])
    open(outp + ".think.txt", "w", encoding="utf-8").write(
        "\n===T1===\n" + t1["think"] + "\n===T2===\n" + t2["think"] + "\n===T3===\n" + t3["think"])
print(json.dumps(out, ensure_ascii=False))
