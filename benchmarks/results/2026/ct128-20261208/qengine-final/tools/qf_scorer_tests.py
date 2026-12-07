#!/usr/bin/env python3
"""qf_scorer_tests.py — юнит-тесты скореров серии (ТЗ §5.3/§5.4).

Проверяют: (1) вердикт кода = независимые тесты, self-check справочно;
(2) подсчёт слов lc06 (русский текст, ID, PLC-теги, числа с единицами,
пунктуация не считается); (3) числовые допуски lc01; (4) Unicode-дефисы и
дистракторы lc02. Запуск: python3 -I qf_scorer_tests.py. Выход 0 = OK.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lc_scorer   # noqa: E402
import qf_scorer   # noqa: E402

FAILS = []


def chk(name, cond):
    if not cond:
        FAILS.append(name)


def fence(code):
    return "```python\n%s\n```" % code


REF = (
    "def normalize(value, lo, hi, out_lo, out_hi):\n"
    "    for x in (value, lo, hi, out_lo, out_hi):\n"
    "        if isinstance(x, bool) or not isinstance(x, (int, float)):\n"
    "            raise TypeError('numeric required')\n"
    "    if hi <= lo:\n"
    "        raise ValueError('hi must be > lo')\n"
    "    if out_hi <= out_lo:\n"
    "        raise ValueError('out_hi must be > out_lo')\n"
    "    v = min(max(value, lo), hi)\n"
    "    t = (v - lo) / (hi - lo)\n"
    "    return round(out_lo + t * (out_hi - out_lo), 3)\n")

# эталонная реализация с ОШИБОЧНЫМ self-assert'ом модели (как в серии:
# ждала 33.33 вместо round3=33.333) — независимые тесты спасают вердикт
REF_BADSELF = REF + ('if __name__ == "__main__":\n'
                     "    assert normalize(10, 0, 30, 0, 100) == 33.33\n")
# баг: нет clamp по hi, но самопроверка модели это не ловит
BAD = REF.replace("v = min(max(value, lo), hi)", "v = max(value, lo)") + \
    ('if __name__ == "__main__":\n'
     "    assert normalize(12, 4, 20, 0, 100) == 50\n")

r = qf_scorer.score_code_final(fence(REF), {})
chk("ref-indep", r["indep_pass"] is True)
chk("ref-pass", r["pass"] is True)
r2 = qf_scorer.score_code_final(fence(REF_BADSELF), {})
chk("badself-self", r2["self_pass"] is False)
chk("badself-indep", r2["indep_pass"] is True)
chk("badself-pass", r2["pass"] is True)   # самопроверка не отменяет indep
r3 = qf_scorer.score_code_final(fence(BAD), {})
chk("bad-self", r3["self_pass"] is True)
chk("bad-indep", r3["indep_pass"] is False)
chk("bad-pass", r3["pass"] is False)
r4 = qf_scorer.score_code_final("Просто текст без кода.", {})
chk("nocode", r4.get("reason") == "no code block")

# ---- lc06: слова как текстовый процессор, рубрика по образцу ----
BASE = ("Отчёт по инциденту INC-1287 на агрегате M-204. "
        "Причина: ослабление контактной группы зажима XT12-17 (X12:17). "
        "Замеры: сопротивление 2,7 Ом при норме до 0,05 Ом; напряжение "
        "просело до 18,6 В. Цепочка: ALM-204-17 → DI_204_FB_LOSS → X12:17 → "
        "KM-204:A1 подтверждена. Хронология: ревизия R17 утверждена в 14:02, "
        "лог LOG-2231. PS-24A не относится к инциденту; PS-LOG-88 это "
        "подтверждает. F-OC-12 — сверхток не подтверждён. Устранение: WO-7714 "
        "замена зажима, после ремонта 0,03 Ом. Чертёж DRAW-042, шильд DS-301, "
        "тег PLC-204.")
KEY6 = {"maximum_score": 10}
# считаем базовый текст как скорер: стрелки/пунктуация словом не считаются
n0 = len([t for t in BASE.split() if re.search(r"\w", t, re.UNICODE)])
text402 = BASE + " " + " ".join(["проверка"] * (402 - n0))
r6 = lc_scorer.score_lc06(lc_scorer._uni(text402), KEY6)
chk("lc06-wc402", r6["word_count"] == 402)
chk("lc06-score10", r6["score"] == 10)
chk("lc06-strict", r6["word_count_strict_range"] is True)
chk("lc06-pass", r6["pass"] is True)
r6b = lc_scorer.score_lc06(lc_scorer._uni(BASE + " " + " ".join(
    ["проверка"] * (600 - n0))), KEY6)
chk("lc06-wc600", r6b["word_count"] == 600)
chk("lc06-over-range", r6b["pass"] is False)
# чистая пунктуация словом не считается; дефисы-Unicode нормализуются
r6c = lc_scorer.score_lc06(lc_scorer._uni(BASE + " — – · | ),"), KEY6)
chk("lc06-punct-not-word", r6c["word_count"] == n0)
chk("uni-dash", lc_scorer._uni("INC‑1288") == "INC-1288")
chk("uni-nbsp", lc_scorer._uni("2 7 Ом") == "2 7 Ом")

# ---- lc01: числовые допуски и строки статуса ----
K1 = {"exact_fields": {"resistance_ohm": 2.7, "status": "approved"}}
r1 = lc_scorer.score_lc01('{"resistance_ohm": "2,7 Ом", "status": "APPROVED '
                          'нарядом R17"}', K1)
chk("lc01-num-str", r1["pass"] is True)
r1b = lc_scorer.score_lc01('{"resistance_ohm": "2.9 Ом", "status": "approved"}',
                           K1)
chk("lc01-num-fail", r1b["pass"] is False)

# ---- lc02: неразрывные дефисы в дистракторах, окно исключения ----
T2 = ("X12:17: зажим ослаблен, сопротивление 2,7 Ом, просадка 18,6 В. "
      "PS‑24A — блок питания соседнего привода, исключён. "
      "F‑OC‑12 (INC‑1286) не относится к причине.")
r2b = lc_scorer.score_lc02(lc_scorer._uni(T2), {})
chk("lc02-distr-1288", r2b["distractors"]["INC-1288"]["excluded"] is True)
chk("lc02-distr-1286", r2b["distractors"]["INC-1286"]["excluded"] is True)
chk("lc02-pass", r2b["pass"] is True)
# без маркера исключения (во всём окне ±1 предложение) дистрактор не снят
T2C = ("X12:17: зажим ослаблен, сопротивление 2,7 Ом, просадка 18,6 В. "
       "PS‑24A — блок питания соседнего привода, заменён на складе. "
       "F‑OC‑12 (INC‑1286) — плановый фон.")
r2c = lc_scorer.score_lc02(lc_scorer._uni(T2C), {})
chk("lc02-distr-no-cue", r2c["distractors"]["INC-1288"]["excluded"] is False)
# «другой» тоже маркер — «другой блок питания» снимает дистрактор
T2D = T2C.replace("блок питания соседнего привода, заменён на складе",
                  "другой блок питания")
r2d = lc_scorer.score_lc02(lc_scorer._uni(T2D), {})
chk("lc02-distr-drugoy", r2d["distractors"]["INC-1288"]["excluded"] is True)

print("SCORER_TESTS_FAILS=%d" % len(FAILS))
if FAILS:
    print(",".join(FAILS))
sys.exit(1 if FAILS else 0)
