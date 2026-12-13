#!/usr/bin/env python3
# cache5.py — ТЗ №5 этап C: сценарии кэширования контекста (одна строка JSON на выстрел в stdout).
# Запуск: python3 -I cache5.py <URL> <TZ5> <SCENARIO> [args...]
# SCENARIO: s1 <doc> <keyname> <label> | s2 <doc> <keyname> <label> | s3 <doc> <keyname> <label>
#           s4 <docA> <keyA> <docB> <keyB> <label> | par2 <docA> <docB> <label>
import json, re, sys, time, urllib.request

KEYS = {
    "NS32": "/opt/ct128-lab/tz3/docs/answers-key-speed.json",
    "NS64": "/opt/ct128-lab/tz3/docs/answers-key-speed.json",
    "NS124": "/opt/ct128-lab/tz3/docs/answers-key-speed.json",
    "B32": "/opt/ct128-lab/tz3/docs/answers-key-quality.json",
    "B64": "/opt/ct128-lab/tz3/docs/answers-key-quality.json",
    "B124": "/opt/ct128-lab/tz3/docs/answers-key-quality.json",
    "C8": "/opt/ct128-lab/tz4/docs/answers-key-ctx.json",
    "C128": "/opt/ct128-lab/tz4/docs/answers-key-ctx.json",
}

def get_key(name):
    sec = name
    path = KEYS[name]
    return json.load(open(path, encoding="utf-8"))[sec]

def chat(url, msgs, maxtok=200, tag_seed=4242):
    body = {"messages": msgs, "stream": True, "stream_options": {"include_usage": True},
            "cache_prompt": True, "seed": tag_seed, "temperature": 0.0, "max_tokens": maxtok}
    req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    t0 = time.time(); tt_r = None; tt_c = None
    content = []; reasoning = []; finish = None
    timings = {}; usage = {}
    with urllib.request.urlopen(req, timeout=1200) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            try: obj = json.loads(line[6:])
            except Exception: continue
            if isinstance(obj.get("timings"), dict): timings = obj["timings"]
            if isinstance(obj.get("usage"), dict): usage = obj["usage"]
            for ch in (obj.get("choices") or []):
                if ch.get("finish_reason"): finish = ch["finish_reason"]
                d = ch.get("delta") or {}
                rc = d.get("reasoning_content")
                cc = d.get("content")
                if rc and tt_r is None: tt_r = round(time.time() - t0, 2)
                if cc and tt_c is None: tt_c = round(time.time() - t0, 2)
                if rc: reasoning.append(rc)
                if cc: content.append(cc)
    ans = "".join(content); think = "".join(reasoning)
    return {"ttft_r": tt_r, "ttft_c": tt_c,
            "wall": round(time.time() - t0, 2), "finish": finish,
            "prompt_n": timings.get("prompt_n") or usage.get("prompt_tokens"),
            "cache_n": timings.get("cache_n"),
            "gen_n": timings.get("predicted_n") or usage.get("completion_tokens"),
            "prefill_tps": timings.get("prompt_per_second"),
            "decode_tps": timings.get("predicted_per_second"),
            "content": ans, "think_len": len(think),
            "nonempty": bool(ans.strip())}

def needle_check(ans, key):
    items = key.get("codes", []) + key.get("values", [])
    found = [x for x in items if x in ans]
    return f"{len(found)}/{len(items)}", found

def gpu_rss():
    import subprocess
    try:
        v = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10).stdout.strip().splitlines()[0]
    except Exception:
        v = None
    try:
        rss = None
        for l in open("/proc/meminfo", encoding="utf-8"):
            pass
    except Exception:
        pass
    return v

def row(scenario, label, shot, doc, r, key=None):
    found, items = (needle_check(r["content"], key) if key else (None, None))
    out = {"scenario": scenario, "label": label, "shot": shot, "doc": doc.split("/")[-1],
           "ttft_r": r["ttft_r"], "ttft_c": r["ttft_c"], "wall_s": r["wall"],
           "prompt_n": r["prompt_n"], "cache_n": r["cache_n"], "gen_n": r["gen_n"],
           "prefill_tps": r["prefill_tps"], "decode_tps": r["decode_tps"],
           "finish": r["finish"], "nonempty": r["nonempty"], "content_chars": len(r["content"]),
           "found": found, "found_items": items, "vram_mb": gpu_rss(),
           "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    print(json.dumps(out, ensure_ascii=False))
    return out

Q_FULL = "Найди в документе три контрольных строки формата INC-XXXX и три значения формата К-XXXX-СЛОВО. Выведи ровно эти шесть значений, каждое на отдельной строке, без пояснений."
Q_VALS = "Найди в документе три значения формата К-XXXX-СЛОВО и выведи ровно их, каждое на отдельной строке, без пояснений."

def s1(url, tz5, doc, keyname, label):
    key = get_key(keyname)
    msgs = [{"role": "user", "content": open(doc, encoding="utf-8").read() + "\n\n" + Q_FULL}]
    r1 = chat(url, msgs)
    row("s1_repeat", label, "cold", doc, r1, key)
    r2 = chat(url, msgs)
    row("s1_repeat", label, "warm", doc, r2, key)
    return [r1, r2]

def s2(url, tz5, doc, keyname, label):
    key = get_key(keyname)
    m1 = [{"role": "user", "content": open(doc, encoding="utf-8").read() + "\n\n" + Q_FULL}]
    r1 = chat(url, m1)
    row("s2_continue", label, "turn1", doc, r1, key)
    m2 = m1 + [{"role": "assistant", "content": r1["content"]},
               {"role": "user", "content": "Сколько всего контрольных строк INC-XXXX ты нашёл? Ответь одним числом."}]
    r2 = chat(url, m2)
    row("s2_continue", label, "turn2", doc, r2, None)
    return [r1, r2]

def s3(url, tz5, doc, keyname, label):
    key = get_key(keyname)
    doc_txt = open(doc, encoding="utf-8").read()
    r1 = chat(url, [{"role": "user", "content": doc_txt + "\n\n" + Q_FULL}])
    row("s3_edit", label, "orig_q", doc, r1, key)
    r2 = chat(url, [{"role": "user", "content": doc_txt + "\n\n" + Q_VALS}])
    row("s3_edit", label, "edited_q", doc, r2, key)
    return [r1, r2]

def s4(url, tz5, docA, keyA, docB, keyB, label):
    kA, kB = get_key(keyA), get_key(keyB)
    mA = [{"role": "user", "content": open(docA, encoding="utf-8").read() + "\n\n" + Q_FULL}]
    mB = [{"role": "user", "content": open(docB, encoding="utf-8").read() + "\n\n" + Q_FULL}]
    rA1 = chat(url, mA); row("s4_alt", label, "A1", docA, rA1, kA)
    rB = chat(url, mB); row("s4_alt", label, "B1", docB, rB, kB)
    rA2 = chat(url, mA); row("s4_alt", label, "A2_return", docA, rA2, kA)
    # проверка смешивания: в ответе A2 не должно быть игл документа B
    cross = [x for x in kB.get("codes", []) + kB.get("values", []) if x in rA2["content"]]
    print(json.dumps({"scenario": "s4_alt", "label": label, "shot": "A2_crosscheck",
                      "cross_from_B": cross, "mix_clean": len(cross) == 0}, ensure_ascii=False))
    return [rA1, rB, rA2]

def par2(url, tz5, docA, docB, label):
    import threading
    res = {}
    def go(name, doc):
        key = None
        for kn, path_ok in (("NS32", True), ("B32", True)):
            pass
        msgs = [{"role": "user", "content": open(doc, encoding="utf-8").read() + "\n\n" + Q_FULL}]
        res[name] = chat(url, msgs, maxtok=256)
    tA = threading.Thread(target=go, args=("A", docA))
    tB = threading.Thread(target=go, args=("B", docB))
    t0 = time.time()
    tA.start(); tB.start(); tA.join(); tB.join()
    group_wall = round(time.time() - t0, 2)
    for name in ("A", "B"):
        r = dict(res[name]); r.pop("content", None)
        print(json.dumps({"scenario": "par2", "label": label, "shot": name,
                          "group_wall_s": group_wall, **r}, ensure_ascii=False))
    tot = (res["A"]["gen_n"] or 0) + (res["B"]["gen_n"] or 0)
    walls = max(res["A"]["wall"], res["B"]["wall"])
    print(json.dumps({"scenario": "par2", "label": label, "shot": "summary",
                      "sum_gen_n": tot, "sum_tps": round(tot / walls, 1) if walls else None,
                      "wall_A": res["A"]["wall"], "wall_B": res["B"]["wall"]}, ensure_ascii=False))

if __name__ == "__main__":
    url, tz5, scen = sys.argv[1], sys.argv[2], sys.argv[3]
    a = sys.argv[4:]
    if scen == "s1": s1(url, tz5, a[0], a[1], a[2])
    elif scen == "s2": s2(url, tz5, a[0], a[1], a[2])
    elif scen == "s3": s3(url, tz5, a[0], a[1], a[2])
    elif scen == "s4": s4(url, tz5, a[0], a[1], a[2], a[3], a[4])
    elif scen == "par2": par2(url, tz5, a[0], a[1], a[2])
    else: print(json.dumps({"err": "unknown scenario"})); sys.exit(2)
