#!/usr/bin/env python3
"""qf_scorer.py — обёртка скоринга CT128-QE-FINAL-v1.

Для задач кода ОФИЦИАЛЬНЫЙ verdict — независимые тесты qf_code_tests.py
(реализация спецификации, написана автором серии). Самопроверка модели
сохраняется справочно (self_pass). Остальные задачи — lc_scorer v3 без
изменений (exact/rubric с Unicode-нормализацией).
"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lc_scorer  # noqa: E402

TESTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qf_code_tests.py")


def score_code_final(text, key):
    res = lc_scorer.score_code(lc_scorer._uni(text or ""), key)
    res["self_pass"] = res.get("pass", False)
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", text or "", re.DOTALL)
    code = "\n\n".join(blocks).strip()
    res["indep_pass"] = False
    if code:
        d = tempfile.mkdtemp(prefix="qf-indep-")
        p = os.path.join(d, "solution.py")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(code)
        try:
            cp = subprocess.run([sys.executable, TESTS, p], capture_output=True,
                                text=True, timeout=60)
            res["indep_pass"] = cp.returncode == 0
            res["indep_tail"] = ((cp.stdout or "") + (cp.stderr or ""))[-300:]
        except subprocess.TimeoutExpired:
            res["indep_tail"] = "timeout"
    # вердикт серии = независимые тесты (формулировка директивы); self-check
    # модели — справочно (ловим случай, когда сами assert'ы модели ошибочны)
    res["pass"] = bool(res["indep_pass"])
    return res


def score_task(task_id, answer):
    if task_id.startswith("code"):
        return score_code_final(answer, {})
    return lc_scorer.score_task(task_id, answer)
