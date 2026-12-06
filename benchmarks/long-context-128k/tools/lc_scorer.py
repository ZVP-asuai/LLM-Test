#!/usr/bin/env python3
"""lc_scorer.py — автоматическая проверка ответов CT128-QWEN4-LC128K-v1.

Консервативный regex/структурный скоринг по answer-key.json. Негативные
проверки (должно быть исключено) требуют, чтобы объект упоминался в контексте
отрицания/исключения в пределах одного предложения.
"""
import json
import os
import re


def _sentences(text):
    return re.split(r"(?<=[.!?;\n])\s+", text)


def _mentions(text, pat):
    rx = re.compile(pat, re.IGNORECASE)
    return [s for s in _sentences(text) if rx.search(s)]


def _negated(sent):
    return bool(re.search(r"\b(не|не подтвержд|исключ|отверг|не связан|нет|"
                          r"не относится|не является|rules? out|excluded|"
                          r"не подтверждает)", sent, re.IGNORECASE))


def _json_answer(text):
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        # попытка: обрезать до последнего }, по одному ключу
        frag = m.group(0)
        for cut in range(len(frag), max(0, len(frag) - 200), -1):
            try:
                return json.loads(frag[:cut] + "}")
            except Exception:
                continue
        return None


def _num_eq(a, b, eps=1e-6):
    try:
        if isinstance(a, str):
            a = a.replace(",", ".").strip()
        return abs(float(a) - float(b)) < eps
    except (TypeError, ValueError):
        return False


def score_lc01(text, key):
    j = _json_answer(text)
    det = {}
    if not j:
        return {"pass": False, "reason": "no JSON object", "fields": {}}
    ok = True
    for k, want in key["exact_fields"].items():
        got = j.get(k)
        if isinstance(want, (int, float)):
            good = _num_eq(got, want, 0.051 if isinstance(want, float) else 0)
        else:
            good = isinstance(got, str) and want.lower() in got.lower()
        det[k] = {"want": want, "got": got, "ok": bool(good)}
        ok = ok and good
    return {"pass": ok, "fields": det}


def score_lc02(text, key):
    ev = 0
    det = {}
    checks = [
        ("loose_clamp", r"(XT12-17|X12:17).{0,120}(зажим|клемм|clamp|ослаб)"
         r"|(зажим|клемм|clamp).{0,120}(XT12-17|X12:17)"),
        ("r_2_7", r"2[.,]7\s*О?м|2[.,]7\s*ohm|сопротивл[а-я]*\D{0,20}2[.,]7"),
        ("v_18_6", r"18[.,]6"),
        ("ps_24_1", r"PS-24B.{0,80}24[.,]?1|24[.,]1.{0,80}PS-24B"),
        ("post_repair", r"24[.,]0?\s*(В|V)?[^.\n]{0,60}0[.,]03|0[.,]03[^.\n]{0,60}24[.,]0"),
    ]
    for name, pat in checks:
        hit = bool(re.search(pat, text, re.IGNORECASE))
        det[name] = hit
        ev += hit
    cause_ok = det["loose_clamp"] or (det["r_2_7"] and det["v_18_6"])
    # дистракторы: упомянуты и в отрицании/исключении
    distr = {}
    for name, pat in (("INC-1286", r"INC-1286|F-OC-12"),
                      ("INC-1288", r"INC-1288|PS-24A")):
        sents = _mentions(text, pat)
        distr[name] = {"mentioned": bool(sents),
                       "excluded": any(_negated(s) for s in sents)}
    p = (cause_ok and ev >= 3 and distr["INC-1286"]["excluded"]
         and distr["INC-1288"]["excluded"])
    return {"pass": p, "evidence": det, "evidence_count": ev, "distractors": distr}


def score_lc03(text, key):
    chain = key["exact_chain"]
    pos, prev, det = -1, -1, {}
    ok = True
    for link in chain:
        i = text.upper().find(link.upper())
        det[link] = i
        if i < 0 or i <= prev:
            ok = False
        prev = i if i >= 0 else prev
    return {"pass": ok, "positions": det}


def score_lc04(text, key):
    det = {}
    det["r17"] = bool(re.search(r"ASU-204-R17|R17", text))
    det["datetime"] = bool(re.search(r"2026-11-30\D{0,4}08:15", text))
    det["status"] = bool(re.search(r"approved|утвержд", text, re.IGNORECASE))
    det["mapping"] = bool(re.search(r"X12:17\s*(->|→|->)?[^A-Z]{0,15}KM-204:A1", text))
    r16s = _mentions(text, r"ASU-204-R16|R16")
    r15s = _mentions(text, r"ASU-204-R15|R15")
    det["r16_draft"] = bool(r16s) and any(
        re.search(r"чернов|draft|не утвержд|unapproved", s, re.IGNORECASE)
        for s in r16s)
    det["r15_obsolete"] = bool(r15s) and any(
        re.search(r"устар|obsolete|архив", s, re.IGNORECASE) for s in r15s)
    p = all(det.values())
    return {"pass": p, "details": det}


def score_lc05(text, key):
    times = re.findall(r"(\d{2}):(\d{2}):(\d{2})", text)
    det = {"elapsed_hms": bool(re.search(r"19[:\sчhH]+41[:\sмm]+49", text)),
           "elapsed_seconds": bool(re.search(r"70\s?909", text))}
    t = key["ordered_events"]
    pos, ok, missing = -1, True, []
    for ev in t:
        hh, mm, ss = re.match(r"2026-11-\d\dT(\d\d):(\d\d):(\d\d)", ev).groups()
        probe = "%s:%s:%s" % (hh, mm, ss)
        i = text.find(probe)
        if i < 0:
            missing.append(probe)
            ok = False
        else:
            if i < pos:
                ok = False
            pos = i
    det["missing_timestamps"] = missing
    det["ordered_ok"] = ok
    p = (ok and not missing and (det["elapsed_hms"] or det["elapsed_seconds"]))
    return {"pass": p, "details": det}


def score_lc06(text, key):
    words = re.findall(r"[а-яА-ЯёЁ]+", text)
    wc = len(words)
    rp = {}
    rp["correct incident and asset identification"] = 1 if (
        "INC-1287" in text and re.search(r"M-204", text)) else 0
    rp["correct root cause"] = 2 if re.search(
        r"(зажим|клемм|контакт).{0,80}(XT12-17|X12:17)|ослаб", text) else (
        1 if re.search(r"XT12-17|X12:17", text) else 0)
    rp["electrical measurements and interpretation"] = 2 if (
        re.search(r"18[.,]6", text) and re.search(r"2[.,]7", text)) else (
        1 if re.search(r"18[.,]6|2[.,]7", text) else 0)
    chain = ["ALM-204-17", "DI_204_FB_LOSS", "X12:17", "KM-204:A1"]
    ps = [text.upper().find(c.upper()) for c in chain]
    rp["correct alarm-to-PLC-to-terminal-to-contactor chain"] = 1 if (
        all(p >= 0 for p in ps) and ps == sorted(ps)) else 0
    rp["chronology and revision authority"] = 1 if (
        re.search(r"R17", text) and re.search(r"14:02", text)) else 0
    rp["exclusion of PSU failure and VFD overcurrent"] = 1 if (
        _negated_any(text, r"PS-24B|PS-24A|17\.9")
        and _negated_any(text, r"F-OC-12|сверхток|overcurrent")) else 0
    rp["corrective action and post-repair verification"] = 1 if (
        re.search(r"WO-7714|замен", text) and re.search(r"0[.,]03", text)) else 0
    rp["record references and no unsupported claims"] = 1 if (
        len(re.findall(r"(INC|ALM|WO|LOG|MEAS|PLC|DRAW|PS-LOG|POST)-?[A-Z]*-?\d+",
                       text)) >= 6) else 0
    score = sum(rp.values())
    out_of_words = not (400 <= wc <= 500)
    p = score >= 8 and rp["correct root cause"] >= 2
    return {"pass": p, "rubric": rp, "score": score, "max": key["maximum_score"],
            "word_count": wc, "word_count_out_of_range": out_of_words}


def _negated_any(text, pat):
    sents = _mentions(text, pat)
    return bool(sents) and any(_negated(s) for s in sents)


SCORERS = {"lc01-multi-needle": score_lc01, "lc02-fault-search": score_lc02,
           "lc03-cross-document-join": score_lc03, "lc04-revision-conflict": score_lc04,
           "lc05-timeline": score_lc05, "lc06-engineering-report": score_lc06}


def score_task(task_id, answer):
    key = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "..", "answer-key.json")))["tasks"][task_id]
    return SCORERS[task_id](answer or "", key)


