#!/usr/bin/env python3
# rescore4.py — ТЗ №4: честный офлайн-рескоринг качества q4_0 vs q6k из сохранённых ответов.
# Запуск на CT128: python3 -I /opt/ct128-lab/tz4/scripts/rescore4.py
# Исправляет матчинг тестов (по суффиксу имени файла + тег модели в cfg), добавляет эталоны.
import json, os, re, subprocess, sys

TZ4 = "/opt/ct128-lab/tz4"
LOG = "/opt/ct128-lab/logs"
KEY = json.load(open("/opt/ct128-lab/tz3/docs/answers-key-quality.json", encoding="utf-8"))["B124"]

raw = []
for l in open(f"{TZ4}/raw4.jsonl", encoding="utf-8"):
    l = l.strip()
    if l:
        try: raw.append(json.loads(l))
        except Exception: pass

def rows_for(m, suffix):
    hits = [r for r in raw
            if (r.get("test") or "").endswith(suffix) and (m in (r.get("cfg") or ""))]
    return hits[-1] if hits else None

def load(m, task, kind="answer"):
    p = f"{TZ4}/answers/quality_{m}_{task}.{kind}.txt"
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""

def jload(p):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception as e: return {"err": str(e)[:100]}

SPEED_SUFFIX = {"asutp": "tz3-asutp.txt", "unittest": "unittest.txt",
                "math": "math4.txt", "docgen": "docgen-B32.txt",
                "needle124": "prompt-B124.txt"}

results = {}
for m in ("q4_0", "q6k"):
    R = {"model": m}

    # --- unittest: реальное исполнение кода (q2runtest.py, JSON {"answer": код})
    c = load(m, "unittest")
    if c.strip():
        jp = f"/tmp/tz4-uni-{m}.json"
        json.dump({"answer": c}, open(jp, "w", encoding="utf-8"), ensure_ascii=False)
        p = subprocess.run(["python3", "-I", "/opt/ct128-lab/lab/q2runtest.py", jp],
                           capture_output=True, text=True, timeout=180)
        mt = re.search(r"SCORE\s+(\d+)\s*/\s*(\d+)", p.stdout or "")
        R["unittest"] = {"score": f"{mt.group(1)}/{mt.group(2)}" if mt else None,
                         "raw": (p.stdout or p.stderr or "").strip()[:120], "chars": len(c)}
    else:
        R["unittest"] = {"score": None, "note": "no answer file"}

    # --- math: эталоны 995 / 3780 / «нет» (импликация)
    c = load(m, "math")
    a1 = bool(re.search(r"995", c)); a2 = bool(re.search(r"3780", c))
    a3 = bool(re.search(r"(не\s+активен|неактивен|невозможно|не\s+может|сигнал\s+A\s+не|ложн|нет\s*[,.]|—\s*нет)", c, re.I))
    R["math"] = {"a1_995": a1, "a2_3780": a2, "a3_no": a3,
                 "n_correct": int(a1) + int(a2) + int(a3), "chars": len(c)}

    # --- needle124: ключ B124 (3 кода + 3 значения)
    c = load(m, "needle124")
    found = [v for v in KEY["codes"] + KEY["values"] if v in c]
    extra = set(re.findall(r"INC-\d+", c)) - set(KEY["codes"])
    extra |= {x for x in re.findall(r"К-\d+-[А-ЯЁ]+", c)} - set(KEY["values"])
    R["needle124"] = {"found": f"{len(found)}/6", "found_items": found,
                      "confused": len(extra), "extra": sorted(extra)[:6], "chars": len(c)}

    # --- asutp: рубрика DI/DO/AI/AO, Modbus/OPC UA/SCADA, >=5 причин, план с приоритетами
    c = load(m, "asutp")
    kws = ["DI", "DO", "AI", "AO", "Modbus", "OPC", "SCADA", "причин", "приорит", "диагност", "ПЛК"]
    hits = [k for k in kws if re.search(re.escape(k), c, re.I)]
    causes = len(re.findall(r"(?m)^\s*\d+\s*[.)]", c))
    R["asutp"] = {"kw_hits": len(hits), "kws": hits, "numbered_items": causes,
                  "chars": len(c), "ok": len(hits) >= 8 and causes >= 5 and len(c) > 1500}

    # --- docgen: ключевые числа/термины из лога, список, отсутствие CJK
    c = load(m, "docgen")
    kw2 = ["выгружено", "канал", "простой", "сообщений", "калибровк", "резервн", "retention", "ГиБ"]
    h2 = [k for k in kw2 if k.lower() in c.lower()]
    R["docgen"] = {"kw_hits": len(h2), "kws": h2,
                   "has_list": bool(re.search(r"(?m)^\s*[-*\d]", c)),
                   "cjk": len(re.findall(r"[\u4e00-\u9fff]", c)), "chars": len(c)}

    # --- dialog: лог dialog4.py (3 хода, память t2->t1)
    dp = f"{LOG}/tz4-q-dialog-{m}.json"
    if os.path.exists(dp):
        D = jload(dp); turns = D.get("turns", {})
        ok = bool(turns) and all(t.get("nonempty") and t.get("finish") == "stop" for t in turns.values())
        t1t = (turns.get("t1") or {}).get("answer_tail", "")
        t2t = (turns.get("t2") or {}).get("answer_tail", "").strip()
        mem = (t2t in t1t) if (t1t and t2t) else None
        R["dialog"] = {"ok": ok, "turns": {k: {kk: v.get(kk) for kk in ("wall_s", "gen_n", "finish", "nonempty")}
                                            for k, v in turns.items()}, "t2_recall_t1": mem}
    else:
        R["dialog"] = {"err": "no dialog log"}

    # --- funcall: сырые строки bench/PYF
    fr = rows_for(m, "funcall-native") or rows_for(m, "fc-native") or rows_for(m, "fcn")
    fs = rows_for(m, "funcall-seq") or rows_for(m, "fc-seq") or rows_for(m, "fcs")
    R["funcall"] = {"native": ({k: fr.get(k) for k in ("ok_http", "finish", "err", "wall_s", "gen_n")} if fr else None),
                    "seq": ({k: fs.get(k) for k in ("ok_http", "finish", "err", "wall_s", "gen_n")} if fs else None)}

    # --- скорость по задачам
    R["speed"] = {}
    for t, suf in SPEED_SUFFIX.items():
        r = rows_for(m, suf)
        if r:
            R["speed"][t] = {k: r.get(k) for k in
                             ("wall_s", "decode_tps", "first_reasoning_s", "first_content_s",
                              "prompt_n", "gen_n", "finish", "content_chars", "nonempty")}
    results[m] = R

out = json.dumps(results, ensure_ascii=False, indent=1)
print(out)
open(f"{TZ4}/rescore-summary.json", "w", encoding="utf-8").write(out + "\n")
# исправленные строки качества в results-quality.jsonl (с пометкой rescored)
with open(f"{TZ4}/results-quality.jsonl", "a", encoding="utf-8") as f:
    ts = __import__("datetime").datetime.now().isoformat(timespec="seconds")
    for m, R in results.items():
        for task in ("unittest", "math", "needle124", "asutp", "docgen", "dialog"):
            v = R.get(task)
            if isinstance(v, dict) and v:
                ok = v.get("score") not in (None, "0/10") if task == "unittest" else \
                     (v.get("n_correct", 0) >= 2 if task == "math" else
                      (v.get("found") == "6/6" if task == "needle124" else
                       bool(v.get("ok")) if task in ("asutp", "dialog") else v.get("kw_hits", 0) >= 5))
                f.write(json.dumps({"engine": "llamacpp", "model": m, "cfg": "rescore",
                                    "task": task, "run": 1, "ok": bool(ok),
                                    "score": v, "ts": ts, "rescored": True}, ensure_ascii=False) + "\n")
print("RESCORE_DONE", file=sys.stderr)
