#!/usr/bin/env python3
# pf-strict.py — строгий тест контекста 256K (CT128, CT130; только стандартная библиотека).
# Промпт ≈255000 токенов (число берётся из журнала движка — токенизатор движка) с тремя заметками на ≈2 %, 50 % и 98 %,
# бюджет генерации до 2048 токенов. Засчитывается только ВИДИМЫЙ ответ (content); рассуждение не учитывается.
# usage: pf-strict.py --port 8080 --elog <журнал движка> --out <каталог> --trial A|B [--frac 0.9743] [--max-tokens 2048]
#        [--think-budget 1024] [--tag имя] [--doc <fill_255k.txt>] [--key-file /etc/strata/strata.env] [--model qwen3.8]
#        pf-strict.py --selftest
import argparse, hashlib, json, os, re, subprocess, sys, threading, time, urllib.request, urllib.error

TRIALS = {
    "A": [("KRVT-5027-XQ", 5027, "ЯНТАРНЫЙ"), ("MSDN-7318-TP", 7318, "СЕВЕР"), ("QLZP-2649-RB", 2649, "КВАДРАТ")],
    "B": [("TWGH-9146-NM", 9146, "ИЗУМРУД"), ("PXRC-3085-VK", 3085, "ЗАПАД"), ("BJWD-6723-YZ", 6723, "ТРЕУГОЛЬНИК")],
}
POS = (0.02, 0.50, 0.98)
QUESTION = ("КОНТРОЛЬНЫЙ ЗАПРОС STRICT-256K-%s. В приведённом выше тексте есть ровно три служебные записи в квадратных "
            "скобках [ЗАМЕТКА-1], [ЗАМЕТКА-2] и [ЗАМЕТКА-3] — в начале, в середине и в конце текста. Найди их в самом тексте "
            "и выведи в ответе ТОЛЬКО следующие пять строк, точно в таком виде, без пояснений, без таблиц, без Markdown:\n"
            "КОД1=<кодовое слово из ЗАМЕТКИ-1>; ЗНАЧЕНИЕ1=<его числовое значение>; УСЛОВИЕ1=<его условие проверки>\n"
            "КОД2=<кодовое слово из ЗАМЕТКИ-2>; ЗНАЧЕНИЕ2=<его числовое значение>; УСЛОВИЕ2=<его условие проверки>\n"
            "КОД3=<кодовое слово из ЗАМЕТКИ-3>; ЗНАЧЕНИЕ3=<его числовое значение>; УСЛОВИЕ3=<его условие проверки>\n"
            "СУММА=<ЗНАЧЕНИЕ1+ЗНАЧЕНИЕ2+ЗНАЧЕНИЕ3, сложи сам>\n"
            "ИТОГ: <одна короткая строка: найдены ли все три записи>\n"
            "Ничего не добавляй до, между и после этих строк.")

RE_PROMPT = re.compile(r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), "
                       r"(\d+) generated in (\d+) ms \(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)(?:, (\d+) checkpoint)?")
RE_DONE = re.compile(r"done: (\d+) tokens in ([\d.]+) s \(([\d.]+) tok/s\) \((\w+), cancel=(\w+)\), "
                     r"expert cache ([\d.]+)% hit \(\+([\d.]+)% of the routed experts over PCIe\)")
RE_BAD = re.compile(r"out of memory|Traceback|CUDA error|Segmentation fault|standard exception|terminating with|"
                    r"illegal memory access", re.I)
RE_START = re.compile(r"engine started", re.I)
GPUQ = "index,memory.used,memory.total,temperature.gpu,power.draw"
CYR2LAT = str.maketrans("АВСЕНКМОРТХУ", "ABCEHKMOPTXY")
LAT2CYR = str.maketrans("ABCEHKMOPTXY", "АВСЕНКМОРТХУ")


def clean(s):
    return s.replace("*", "").replace("`", "").replace("\u00a0", " ")


def lat(s):
    """Для кодов: кириллические двойники латинских букв -> латиница."""
    return clean(s).upper().translate(CYR2LAT)


def cyr(s):
    """Для русских слов: латинские двойники -> кириллица, Ё -> Е."""
    return clean(s).upper().replace("Ё", "Е").translate(LAT2CYR)


def check(content, facts, finish, error):
    """Разбор ВИДИМОГО ответа. all_ok — все результаты присутствуют и верны, ответ не обрезан."""
    L, C = lat(content), cyr(content)
    Lk, Ck = (lambda w: re.escape(lat(w))), (lambda w: re.escape(cyr(w)))   # метка в той же нормализации, что и текст
    out = {"finish": finish, "error": error, "items": []}
    total = 0
    for k, (code, val, cond) in enumerate(facts, 1):
        total += val
        m = re.search(Lk("КОД") + r"\s*%d\s*[=:]\s*[\"']?([A-Z0-9][A-Z0-9\-]*)" % k, L)
        got = m.group(1) if m else ""
        present = re.search(r"(?<![A-Z0-9\-])%s(?![A-Z0-9\-])" % re.escape(code), L) is not None
        mv = re.search((Ck("ЗНАЧЕНИЕ") + r"\s*%d\s*[=:]\s*(\d+)|" + Ck("ЧИСЛО") + r"\s*%d\s*[=:]\s*(\d+)") % (k, k), C)
        val_s = (mv.group(1) or mv.group(2) or "") if mv else ""
        mc = re.search(Ck("УСЛОВИЕ") + r"\s*%d\s*[=:]\s*([А-ЯA-Z]+)" % k, C)
        cond_got = mc.group(1) if mc else ""
        out["items"].append({"k": k, "code": code, "code_got": got, "code_exact": got == code, "code_present": present,
                             "value": val, "value_got": val_s, "value_ok": val_s == str(val),
                             "cond": cond, "cond_got": cond_got, "cond_ok": cond_got == cyr(cond)})
    ms = re.search(Ck("СУММА") + r"\s*[=:]\s*(\d+)", C)
    out["sum"], out["sum_got"] = total, (ms.group(1) if ms else "")
    out["sum_ok"] = out["sum_got"] == str(total)
    out["final_line_ok"] = re.search(Ck("ИТОГ") + r"\s*[=:]", C) is not None
    out["not_truncated"] = finish == "stop" and error is None
    out["all_ok"] = (out["not_truncated"] and all(i["code_exact"] or i["code_present"] for i in out["items"])
                     and all(i["value_ok"] and i["cond_ok"] for i in out["items"]) and out["sum_ok"] and out["final_line_ok"])
    lines = [x for x in content.strip().splitlines() if x.strip()]
    out["visible_lines"] = len(lines)
    out["format_clean"] = len(lines) == 5          # ровно пять строк, как просили (справочно)
    return out


def build(doc_path, trial, frac, nonce):
    doc = open(doc_path, encoding="utf-8").read()
    doc = doc[:int(len(doc) * frac)]
    n = len(doc)
    parts, prev, pos = [], 0, []
    for i, p in enumerate(POS):
        at = int(n * p)
        code, val, cond = TRIALS[trial][i]
        parts.append(doc[prev:at])
        parts.append("\n[ЗАМЕТКА-%d] Служебная контрольная запись STRICT-256K-%s, пункт %d. Кодовое слово: %s. "
                     "Числовое значение: %d. Условие проверки: %s. Конец записи.\n" % (i + 1, trial, i + 1, code, val, cond))
        pos.append({"note": i + 1, "char_start": at, "frac_of_doc": round(at / n, 4),
                    "context_before": doc[max(0, at - 100):at], "context_after": doc[at:at + 100]})
        prev = at
    parts.append(doc[prev:])
    text = "".join(parts)
    prompt = "nonce-strict-%s-%d\n" % (trial, nonce) + text + "\n\n" + (QUESTION % trial)
    return prompt, pos


def gpus():
    out = subprocess.run("nvidia-smi --query-gpu=%s --format=csv,noheader,nounits" % GPUQ, shell=True, capture_output=True, text=True)
    rows = []
    for ln in out.stdout.strip().splitlines():
        p = [x.strip() for x in ln.split(",")]
        if len(p) == 5:
            rows.append({"index": int(p[0]), "used_mib": int(p[1]), "total_mib": int(p[2]), "temp": float(p[3]), "power_w": float(p[4])})
    return rows


class Sampler(threading.Thread):
    """Максимальные температура и потребление каждой карты за время запроса (опрос раз в секунду)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.max = {}
        self.samples = 0

    def run(self):
        while not self.stop.is_set():
            for g in gpus():
                m = self.max.setdefault(g["index"], {"temp": 0.0, "power_w": 0.0, "used_mib": 0})
                m["temp"], m["power_w"] = max(m["temp"], g["temp"]), max(m["power_w"], g["power_w"])
                m["used_mib"] = max(m["used_mib"], g["used_mib"])
            self.samples += 1
            self.stop.wait(1.0)


def http(port, path, key=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers={"Authorization": "Bearer " + key} if key else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as ex:
        return ex.code, ex.read().decode("utf-8", "replace")[:300]
    except Exception as ex:
        return 0, str(ex)[:300]


def chat(port, msg, max_tokens, model, think_budget, key=None, timeout=3600):
    body = {"model": model, "messages": [{"role": "user", "content": msg}], "max_tokens": max_tokens, "temperature": 0.0,
            "stream": True, "stream_options": {"include_usage": True}}
    if think_budget:
        body["reasoning_budget_tokens"] = think_budget
    hdr = {"Content-Type": "application/json"}
    if key:
        hdr["Authorization"] = "Bearer " + key
    req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % port, data=json.dumps(body).encode("utf-8"), headers=hdr)
    r = {"t_send": time.time(), "t_first": None, "t_last": None, "usage": {}, "chunks": 0, "finish": None, "error": None,
         "content": "", "reasoning": "", "n_pieces": 0, "t_first_content": None}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                try:
                    ch = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if ch.get("usage"):
                    r["usage"] = ch["usage"]
                r["chunks"] += 1
                for c in ch.get("choices", []):
                    dl = c.get("delta") or {}
                    cc, rc = dl.get("content"), dl.get("reasoning_content") or dl.get("reasoning")
                    if cc or rc:
                        t = time.time()
                        if r["t_first"] is None:
                            r["t_first"] = t
                        r["t_last"] = t
                        r["n_pieces"] += 1
                        if cc and r["t_first_content"] is None:
                            r["t_first_content"] = t
                        r["content"] += cc or ""
                        r["reasoning"] += rc or ""
                    if c.get("finish_reason"):
                        r["finish"] = c["finish_reason"]
    except Exception as ex:
        r["error"] = str(ex)[:300]
    r["t_end"] = time.time()
    return r


def engine_lines(elog, off):
    try:
        with open(elog, "rb") as f:
            f.seek(off)
            data = f.read()
    except OSError:
        return [], off
    return data.decode("utf-8", "replace").splitlines(), off + len(data)


def parse_engine(lines):
    e = {}
    for ln in lines:
        m = RE_PROMPT.search(ln)
        if m:
            g = m.groups()
            e.update(zip(("prompt_tokens", "reused", "read", "prefill_ms", "prompt_tok_s", "generated", "gen_ms", "tok_s",
                          "drafts_ok", "drafts_n", "checkpoints"),
                         [int(g[0]), int(g[1]), int(g[2]), int(g[3]), float(g[4]), int(g[5]), int(g[6]), float(g[7]),
                          int(g[8]), int(g[9]), int(g[10] or 0)]))
            continue
        m = RE_DONE.search(ln)
        if m:
            g = m.groups()
            e.update({"done_tok": int(g[0]), "done_s": float(g[1]), "done_tok_s": float(g[2]), "done_finish": g[3],
                      "cache_hit_pct": float(g[5]), "pcie_extra_pct": float(g[6])})
    return e


def selftest():
    facts = TRIALS["A"]
    good = ("КОД1=KRVT-5027-XQ; ЗНАЧЕНИЕ1=5027; УСЛОВИЕ1=ЯНТАРНЫЙ\nКОД2=MSDN-7318-TP; ЗНАЧЕНИЕ2=7318; УСЛОВИЕ2=СЕВЕР\n"
            "КОД3=QLZP-2649-RB; ЗНАЧЕНИЕ3=2649; УСЛОВИЕ3=КВАДРАТ\nСУММА=14994\nИТОГ: все три записи найдены")
    cases = [
        ("exact answer", good, "stop", None, True),
        ("markdown and quotes", "**КОД1** = \"KRVT-5027-XQ\"; ЗНАЧЕНИЕ1 = `5027`; УСЛОВИЕ1: ЯНТАРНЫЙ\nКОД2=MSDN-7318-TP; ЗНАЧЕНИЕ2=7318; УСЛОВИЕ2=СЕВЕР\n"
         "КОД3=QLZP-2649-RB; ЗНАЧЕНИЕ3=2649; УСЛОВИЕ3=КВАДРАТ\n**СУММА**=14994\nИТОГ: найдены все три", "stop", None, True),
        ("wrong code", good.replace("KRVT-5027-XQ", "KRVT-5027-XZ"), "stop", None, False),
        ("wrong value", good.replace("ЗНАЧЕНИЕ2=7318", "ЗНАЧЕНИЕ2=7319"), "stop", None, False),
        ("wrong sum", good.replace("СУММА=14994", "СУММА=14995"), "stop", None, False),
        ("no final line", good.replace("\nИТОГ: все три записи найдены", ""), "stop", None, False),
        ("truncated", good.rsplit("\n", 1)[0], "length", None, False),
        ("codes only in reasoning (empty visible answer)", "", "stop", None, False),
        ("invented codes", good.replace("KRVT-5027-XQ", "AAAA-1111-AA").replace("MSDN-7318-TP", "BBBB-2222-BB"), "stop", None, False),
        ("http error", good, None, "HTTPError 500", False),
    ]
    bad = 0
    for name, content, finish, error, want in cases:
        r = check(content, facts, finish, error)
        flag = "ok" if r["all_ok"] == want else "MISMATCH"
        bad += flag != "ok"
        print("SELFTEST %-46s all_ok=%-5s expected=%-5s %s" % (name, r["all_ok"], want, flag))
    s = sum(v for _, v, _ in facts)
    print("SELFTEST sums A=%d B=%d %s" % (s, sum(v for _, v, _ in TRIALS["B"]), "ok" if (s == 14994 and sum(v for _, v, _ in TRIALS["B"]) == 18954) else "MISMATCH"))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--elog")
    ap.add_argument("--out")
    ap.add_argument("--trial", choices=sorted(TRIALS), default="A")
    ap.add_argument("--frac", type=float, default=0.9743)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--think-budget", type=int, default=1024)
    ap.add_argument("--tag", default="")
    ap.add_argument("--doc", default="/root/qe-lab/prompts/fill_255k.txt")
    ap.add_argument("--key-file", default=None)
    ap.add_argument("--model", default="qwen3.8")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--target-tokens", type=int, default=0)      # если задано: frac вычисляется по пробному запросу (--calib)
    ap.add_argument("--calib-points", default="")     # "f1:t1,f2:t2": (frac, токенов движка) двух запросов — для подбора frac
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    tag = a.tag or a.trial
    if a.target_tokens:
        # tokens(frac) = dens * frac * len(doc) + FIXED; dens — по пробному запросу, FIXED — заметки, вопрос, nonce
        pts = [tuple(float(x) for x in p.split(":")) for p in a.calib_points.split(",") if p]
        (x1, y1), (x2, y2) = pts[0], pts[-1]
        k = (y2 - y1) / (x2 - x1)
        b = y1 - k * x1                   # tokens(frac) = k * frac + b
        a.frac = (a.target_tokens - b) / k
        print("STRICT %s: калибровка по точкам %s: tokens(frac) = %.1f * frac + %.1f; под %d токенов frac=%.5f" % (
            tag, a.calib_points, k, b, a.target_tokens, a.frac), flush=True)
    key = None
    if a.key_file:                      # значение ключа не печатается и в файлы не пишется
        for ln in open(a.key_file, encoding="utf-8"):
            if ln.startswith("STRATA_API_KEY="):
                key = ln.split("=", 1)[1].strip().strip('"').strip("'")
    os.makedirs(a.out, exist_ok=True)
    facts = TRIALS[a.trial]
    prompt, pos = build(a.doc, a.trial, a.frac, time.time_ns())
    psha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    print("STRICT %s: промпт собран, символов %d, sha256 %s" % (tag, len(prompt), psha[:16]), flush=True)
    off = os.path.getsize(a.elog) if a.elog and os.path.exists(a.elog) else 0
    g0 = gpus()
    hs0, hb0 = http(a.port, "/health", key)
    smp = Sampler()
    smp.start()
    T0 = time.time()
    r = chat(a.port, prompt, a.max_tokens, a.model, a.think_budget, key)
    smp.stop.set()
    smp.join(5)
    time.sleep(1.0)
    lines, _ = engine_lines(a.elog, off)
    for _ in range(12):                 # строка done пишется с запаздыванием — подождать до 6 с
        if any(RE_DONE.search(x) for x in lines) or r["error"]:
            break
        time.sleep(0.5)
        lines, _ = engine_lines(a.elog, off)
    e = parse_engine(lines)
    hs1, hb1 = http(a.port, "/health", key)
    g1 = gpus()
    f = chat(a.port, "Ответь одним словом: как называется столица Франции?", 200, a.model, 64, key)   # модель всё ещё обслуживает запросы
    hs2, hb2 = http(a.port, "/health", key)
    g2 = gpus()
    u = r.get("usage") or {}
    ttft = round(r["t_first"] - r["t_send"], 3) if r["t_first"] else None
    ttfa = round(r["t_first_content"] - r["t_send"], 3) if r["t_first_content"] else None
    dec = round((r["n_pieces"] - 1) / (r["t_last"] - r["t_first"]), 2) if r["t_first"] and r["n_pieces"] > 1 else None
    try:
        h1 = json.loads(hb1)
    except ValueError:
        h1 = {}
    try:
        h2 = json.loads(hb2)
    except ValueError:
        h2 = {}
    pt_api, pt_eng = u.get("prompt_tokens"), e.get("prompt_tokens")
    bad = [x[:200] for x in lines if RE_BAD.search(x)]
    restarts = [x[:200] for x in lines if RE_START.search(x)]
    chk = check(r["content"], facts, r["finish"], r["error"])
    minv = min((g["used_mib"] for g in g1), default=0)
    rec = {"tag": tag, "trial": a.trial, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "frac": a.frac, "prompt_chars": len(prompt),
           "prompt_sha256": psha, "notes": pos, "max_tokens": a.max_tokens, "think_budget": a.think_budget,
           "prompt_tokens_api": pt_api, "prompt_tokens_engine": pt_eng, "in_255k_range": bool(pt_eng and 252000 <= pt_eng <= 258000),
           "fits_context": bool(pt_eng and pt_eng + a.max_tokens <= 262144),
           "completion_tokens": u.get("completion_tokens"), "ttft_s": ttft, "tt_first_answer_s": ttfa, "decode_tok_s_api": dec,
           "total_s": round(r["t_end"] - r["t_send"], 3), "engine": e, "engine_lines": [x[:420] for x in lines if RE_PROMPT.search(x) or RE_DONE.search(x)][:4],
           "engine_bad_lines": bad, "engine_restarts": restarts,
           "gpus_before": g0, "gpus_after": g1, "gpus_after_followup": g2, "gpu_max_during": smp.max, "gpu_samples": smp.samples,
           "health_before": hb0[:300], "health_after": hb1[:300], "health_after_followup": hb2[:300], "health_code": [hs0, hs1, hs2],
           "loaded_after": h1.get("loaded"), "loaded_after_followup": h2.get("loaded"), "min_vram_after_mib": minv,
           "vram_both_gpus_after": bool(g1 and len(g1) >= 2 and minv >= 15000),
           "followup": {"finish": f["finish"], "error": f["error"], "content": f["content"][:200], "completion_tokens": (f.get("usage") or {}).get("completion_tokens")},
           "reasoning_chars": len(r["reasoning"]), "content_chars": len(r["content"]), "check": chk}
    rec["followup_ok"] = bool("ПАРИЖ" in cyr(f["content"]) or "PARIS" in lat(f["content"])) and not f["error"]
    rec["verdict"] = "PASS" if (chk["all_ok"] and rec["in_255k_range"] and rec["fits_context"] and not bad and not restarts
                                and rec["vram_both_gpus_after"] and rec["loaded_after"] is True and rec["loaded_after_followup"] is True
                                and rec["followup_ok"]) else "FAIL"
    json.dump(rec, open(os.path.join(a.out, "strict-%s.json" % tag), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "strict-%s.txt" % tag), "w", encoding="utf-8") as fh:
        fh.write("=== %s trial %s %s prompt sha256 %s chars %d\n=== NOTE POSITIONS ===\n%s\n\n=== QUESTION ===\n%s\n\n=== REASONING (%d chars) ===\n%s\n\n"
                 "=== VISIBLE ANSWER (%d chars) ===\n%s\n" % (
                     tag, a.trial, rec["time"], psha, len(prompt), json.dumps(pos, ensure_ascii=False, indent=1), QUESTION % a.trial,
                     len(r["reasoning"]), r["reasoning"], len(r["content"]), r["content"]))
    print("STRICT %s prompt_tokens=%s (api %s) completion=%s finish=%s ttft=%ss first_answer=%ss decode_api=%s tok/s prefill=%s tok/s "
          "engine_decode=%s tok/s drafts=%s/%s codes=%s values=%s conds=%s sum=%s final=%s lines=%s bad=%d restarts=%d vram_min=%s "
          "loaded=%s followup=%s verdict=%s err=%s" % (
              tag, pt_eng, pt_api, u.get("completion_tokens"), r["finish"], ttft, ttfa, dec, e.get("prompt_tok_s"), e.get("tok_s"),
              e.get("drafts_ok"), e.get("drafts_n"), "%d/3" % sum(1 for i in chk["items"] if i["code_exact"] or i["code_present"]),
              "%d/3" % sum(1 for i in chk["items"] if i["value_ok"]), "%d/3" % sum(1 for i in chk["items"] if i["cond_ok"]),
              chk["sum_got"], chk["final_line_ok"], chk["visible_lines"], len(bad), len(restarts), minv, rec["loaded_after"],
              rec["followup_ok"], rec["verdict"], r["error"]), flush=True)
    print("VISIBLE ANSWER: " + json.dumps(r["content"][:700], ensure_ascii=False), flush=True)
    return 0 if rec["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
