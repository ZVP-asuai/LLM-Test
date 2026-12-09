#!/usr/bin/env python3
# c5-recheck.py — перепроверка кода из ответов батареи качества C9 (BASE и PIN) одной процедурой для обоих:
# исходная автопроверка stageQ5 берёт ПОСЛЕДНИЙ блок, содержащий подстроку "def <имя>", и на PIN зацепила блок
# find_first_duplicate_index (префиксное совпадение) -> ImportError -> FAIL. Здесь блоки отбираются точным
# совпадением имени (строка "def <имя>("), проверяется каждый подходящий блок; исполняется изолированно python3 -I.
import re, subprocess, os
D = '/root/strata-research-20261208'
HARNESS = {
    "merge_intervals": (
        "import sys\nsys.path.insert(0, %r)\nfrom model_code import merge_intervals\n"
        "assert merge_intervals([]) == []\n"
        "assert merge_intervals([(1, 3), (2, 4), (5, 7)]) == [(1, 4), (5, 7)]\n"
        "assert merge_intervals([(2, 3), (1, 2)]) == [(1, 3)]\n"
        "assert merge_intervals([(1, 9), (2, 3)]) == [(1, 9)]\n"
        "assert merge_intervals([(1, 2), (3, 4), (5, 6)]) == [(1, 2), (3, 4), (5, 6)]\n"
        "assert merge_intervals([(1, 2), (2, 3), (3, 4)]) == [(1, 4)]\n"
        "assert merge_intervals([(5, 5)]) in ([(5, 5)], [])\n"
        "assert merge_intervals([(3, 1)]) in ([(1, 3)], [(3, 1)])\n"
        "assert merge_intervals([(0, 0), (0, 0)]) in ([(0, 0)], [])\n"
        "print('HARNESS_9_OK')\n"),
    "find_first_duplicate": (
        "import sys\nsys.path.insert(0, %r)\nfrom model_code import find_first_duplicate\n"
        "assert find_first_duplicate([1, 2, 3, 2, 4]) in (2, 3)\n"
        "assert find_first_duplicate([1, 2, 3, 4, 2]) in (2, 4)\n"
        "assert find_first_duplicate([]) is None\n"
        "assert find_first_duplicate([1, 2, 3]) is None\n"
        "assert find_first_duplicate([9, 9]) in (1, 9)\n"
        "print('DEBUG_HARNESS_OK')\n"),
}
MARK = {"merge_intervals": "HARNESS_9_OK", "find_first_duplicate": "DEBUG_HARNESS_OK"}
TAGS = {"merge_intervals": "C_code", "find_first_duplicate": "C_debug"}
for fn in ("merge_intervals", "find_first_duplicate"):
    for arm in ("BASE", "PIN"):
        text = open(f'{D}/c5-q-C9-{arm}/answers/{TAGS[fn]}.txt', encoding="utf-8").read()
        blocks = re.findall(r"```python\n(.*?)```", text, re.S)
        loose = [b for b in blocks if f"def {fn}" in b]
        exact = [b for b in blocks if re.search(rf"^\s*def {fn}\(", b, re.M)]
        res = []
        for i, b in enumerate(exact):
            d = f'{D}/c5-recheck/{arm}/{TAGS[fn]}/{i}'
            os.makedirs(d, exist_ok=True)
            with open(f'{d}/model_code.py', 'w', encoding='utf-8') as f:
                f.write(b)
            with open(f'{d}/test_harness.py', 'w', encoding='utf-8') as f:
                f.write(HARNESS[fn] % d)
            try:
                p = subprocess.run(['python3', '-I', f'{d}/test_harness.py'], capture_output=True, text=True, timeout=60, cwd=d)
                res.append(('PASS' if MARK[fn] in p.stdout else 'FAIL', p.stdout.strip()[-60:], p.stderr.strip()[-160:]))
            except Exception as e:
                res.append(('ERROR', str(e)[:120]))
        print(f'{arm} {TAGS[fn]}: python-blocks={len(blocks)} loose_match={len(loose)} exact_match={len(exact)} '
              f'-> {res[0][0] if len(exact) == 1 else res}')
