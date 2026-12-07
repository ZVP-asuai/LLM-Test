#!/usr/bin/env python3
"""lc_scorer.py v2 — автоматическая проверка ответов CT128-QWEN4-LC128K-v1.

Консервативный regex/структурный скоринг по answer-key.json. v2 (по замечаниям
контролёра): числовые сравнения с допуском и разбором чисел из строк
("2.7 Ом", "0,03"); вложенные идентификаторы KM-204 / KM-204:A1 (поиск звена
цепочки пропускает вхождения, являющиеся префиксом более длинного ID);
хронология допускается по первым вхождениям в правильном порядке; полнота
ответа; словесный диапазон lc06 участвует в pass.
v3 (по фактам перепроверки B2): нормализация Юникод-дефисов (U+2010..U+2014,
U+2212 -> ASCII '-') и NBSP в тексте ответа — движки (особенно Seppia) пишут
"INC\u20111288" неразрывным дефисом, из-за чего литеральные поиск/regex давали
ложный FAIL; маркеры исключения дистрактора расширены (другой/иной/отношени/
отклон/опроверг) и для lc02 проверяются в окне ±1 предложение вокруг упоминания.
Self-test: python3 -I test_scorer.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile

_NUM = re.compile(r"-?\d+(?:[.,]\d+)?")

_DASH_MAP = dict.fromkeys(
    [0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212, 0x2043], "-")


def _uni(text):
    return text.replace("\u00a0", " ").translate(_DASH_MAP)


def _sentences(text):
    return re.split(r"(?<=[.!?;\n])\s+", text)


def _mentions(text, pat):
    rx = re.compile(pat, re.IGNORECASE)
    return [s for s in _sentences(text) if rx.search(s)]


_EXCL_CUES = (r"\b(не|нет|исключ|отверг|отклон|опроверг|не связан|"
              r"не относится|отношени|не является|не подтвер|не наш|"
              r"друг(?:ой|ая|ое|ие|их|ему|ой)|инов?|rules? out|excluded)")


def _negated(sent):
    return bool(re.search(_EXCL_CUES, sent, re.IGNORECASE))


def _negated_any(text, pat):
    sents = _mentions(text, pat)
    return bool(sents) and any(_negated(s) for s in sents)


def _json_answer(text):
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        frag = m.group(0)
        for cut in range(len(frag), max(0, len(frag) - 200), -1):
            try:
                return json.loads(frag[:cut] + "}")
            except Exception:
                continue
        return None


def _num_of(x):
    """Число из int/float/строки ('2.7 Ом', '0,03', '≈24.1')."""
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str):
        m = _NUM.search(x.replace("\u00a0", " "))
        if m:
            try:
                return float(m.group(0).replace(",", "."))
            except ValueError:
                return None
    return None


def _tol(want):
    """Допуск: 0.051 абс. для величин >= 1; иначе 5% отн., но не меньше 1e-3."""
    if abs(want) >= 1.0:
        return 0.051
    return max(1e-3, 0.05 * abs(want))


def _num_eq(a, b, eps=1e-6):
    v, w = _num_of(a), _num_of(b)
    return v is not None and w is not None and abs(v - w) <= eps


def _find_after(text, link, start):
    """Первое вхождение link, начиная с start, не являющееся началом более
    длинного ID (для линка без ':' пропускаем вхождения 'LINK:...')."""
    u, L, i = text.upper(), link.upper(), max(start, 0)
    while True:
        j = u.find(L, i)
        if j < 0:
            return -1
        k = j + len(L)
        if ":" not in L and k < len(u) and u[k] == ":":
            i = j + 1
            continue
        return j


def score_lc01(text, key):
    j = _json_answer(text)
    if not j:
        return {"pass": False, "reason": "no JSON object", "fields": {}}
    ok = True
    det = {}
    for k, want in key["exact_fields"].items():
        got = j.get(k)
        if isinstance(want, (int, float)):
            good = _num_of(got) is not None and abs(_num_of(got) - want) <= _tol(want)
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
        ("r_2_7", r"2[.,]7\s*(Ом|Ом|ohm)?\b|сопротивл[а-я]*\D{0,20}2[.,]7"),
        ("v_18_6", r"18[.,]6"),
        ("ps_24_1", r"PS-24B.{0,80}24[.,]?1|24[.,]1.{0,80}PS-24B"),
        ("post_repair", r"24[.,]0?\s*(В|V)?[^.\n]{0,60}0[.,]03|0[.,]03[^.\n]{0,60}24[.,]0"),
    ]
    for name, pat in checks:
        hit = bool(re.search(pat, text, re.IGNORECASE))
        det[name] = hit
        ev += hit
    cause_ok = det["loose_clamp"] or (det["r_2_7"] and det["v_18_6"])
    distr = {}
    all_s = _sentences(text)
    for name, pat in (("INC-1286", r"INC-1286|F-OC-12"),
                      ("INC-1288", r"INC-1288|PS-24A")):
        rx = re.compile(pat, re.IGNORECASE)
        idx = [i for i, s in enumerate(all_s) if rx.search(s)]
        win = sorted({j for i in idx for j in (i - 1, i, i + 1)
                      if 0 <= j < len(all_s)})
        distr[name] = {"mentioned": bool(idx),
                       "excluded": any(_negated(all_s[j]) for j in win)}
    p = (cause_ok and ev >= 3 and distr["INC-1286"]["excluded"]
         and distr["INC-1288"]["excluded"])
    return {"pass": p, "evidence": det, "evidence_count": ev, "distractors": distr}


def score_lc03(text, key):
    pos, det, ok = -1, {}, True
    for link in key["exact_chain"]:
        i = _find_after(text, link, pos + 1)
        det[link] = i
        if i < 0:
            ok = False
        else:
            pos = i
    return {"pass": ok, "positions": det}


def score_lc04(text, key):
    det = {}
    det["r17"] = bool(re.search(r"ASU-204-R17|R17", text))
    det["datetime"] = bool(re.search(r"2026-11-30\D{0,4}08:15", text))
    det["status"] = bool(re.search(r"approved|утвержд", text, re.IGNORECASE))
    det["mapping"] = bool(re.search(r"X12:17\s*(->|→|—|-)?\s*[^A-Za-z]{0,25}KM-204:A1",
                                    text, re.IGNORECASE))
    r16s = _mentions(text, r"ASU-204-R16|R16")
    r15s = _mentions(text, r"ASU-204-R15|R15")
    det["r16_draft"] = bool(r16s) and any(
        re.search(r"чернов|draft|не утвержд|unapproved|отмен", s, re.IGNORECASE)
        for s in r16s)
    det["r15_obsolete"] = bool(r15s) and any(
        re.search(r"устар|obsolete|архив|отмен", s, re.IGNORECASE) for s in r15s)
    p = all(det.values())
    return {"pass": p, "details": det}


def score_lc05(text, key):
    det = {"elapsed_hms": bool(re.search(r"19\D{1,6}41\D{1,6}49", text)),
           "elapsed_seconds": bool(re.search(r"70\s?909", text))}
    pos, ok, missing = -1, True, []
    for ev in key["ordered_events"]:
        hh, mm, ss = re.match(r"2026-11-\d\dT(\d\d):(\d\d):(\d\d)", ev).groups()
        probe = "%s:%s:%s" % (hh, mm, ss)
        i = _find_after(text, probe, pos + 1)
        if i < 0:
            missing.append(probe)
            ok = False
        else:
            pos = i
    det["missing_timestamps"] = missing
    det["ordered_ok"] = ok
    p = (ok and not missing and (det["elapsed_hms"] or det["elapsed_seconds"]))
    return {"pass": p, "details": det}


def score_lc06(text, key):
    # v3.1 (QE-FINAL): счёт слов как в текстовом процессоре (whitespace-токены,
    # содержащие букву/цифру), а не только кириллица: ID-плотный отчёт
    # ("Ссылайся на ID записей") недосчитывался на ~40% при rubric 10/10.
    words = [t for t in text.split() if re.search(r"\w", t, re.UNICODE)]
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
    ps, pos = [], -1
    for c in chain:
        i = _find_after(text, c, pos + 1)
        ps.append(i)
        if i >= 0:
            pos = i
    rp["correct alarm-to-PLC-to-terminal-to-contactor chain"] = 1 if (
        all(p >= 0 for p in ps)) else 0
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
    strict = 400 <= wc <= 500
    # в pass входит диапазон слов с измерительным допуском 10% (360..550)
    p = score >= 8 and rp["correct root cause"] >= 2 and 360 <= wc <= 550
    return {"pass": p, "rubric": rp, "score": score, "max": key["maximum_score"],
            "word_count": wc, "word_count_strict_range": strict}


def score_code(text, key):
    """code-small: ровно один python-блок, self-тесты проходят при прямом
    запуске (stdlib). Код модели исполняется локально (офлайн), timeout 60 c."""
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", text or "", re.DOTALL)
    code = "\n\n".join(blocks).strip()
    res = {"pass": False, "blocks": len(blocks), "code_chars": len(code)}
    if not code:
        res["reason"] = "no code block"
        return res
    d = tempfile.mkdtemp(prefix="qe-score-")
    p = os.path.join(d, "solution.py")
    with open(p, "w", encoding="utf-8") as f:
        f.write(code)
    try:
        cp = subprocess.run([sys.executable, p], capture_output=True,
                            text=True, timeout=60)
        res["exit"] = cp.returncode
        res["pass"] = cp.returncode == 0
        res["stdout_tail"] = (cp.stdout or "")[-240:]
        res["stderr_tail"] = (cp.stderr or "")[-240:]
    except subprocess.TimeoutExpired:
        res["reason"] = "timeout"
    return res


SCORERS = {"lc01-multi-needle": score_lc01, "lc02-fault-search": score_lc02,
           "lc03-cross-document-join": score_lc03, "lc04-revision-conflict": score_lc04,
           "lc05-timeline": score_lc05, "lc06-engineering-report": score_lc06,
           "code-small": score_code}


def score_task(task_id, answer):
    key = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "..", "answer-key.json")))["tasks"][task_id]
    return SCORERS[task_id](_uni(answer or ""), key)
