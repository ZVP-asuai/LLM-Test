#!/usr/bin/env python3
"""q4patch-2gpu.py — разовый патч q4_bench.py для стенда 2xRTX 3080 (CT128, 11.12.2026).

Меняет единственную строку '    extra = extra or {}' внутри server_start() на слияние
профиля из окружения Q4_EXTRA (JSON), чтобы battery/ctl/opt-перезапуски движка
не сбрасывали профиль на одну карту (QE_DEVICES=0). Бэкап: q4_bench.py.bak-20261211.
Идемпотентно: повторный запуск -> ALREADY-PATCHED. Якорь найден не 1 раз -> REFUSED.
"""
import ast
import sys

P = "/root/q4lab/q4_bench.py"
OLD = "    extra = extra or {}\n"
NEW = (
    "    extra = dict(extra or {})\n"
    '    if os.environ.get("Q4_EXTRA"):\n'
    '        extra.update(json.loads(os.environ["Q4_EXTRA"]))\n'
)

s = open(P).read()
if NEW in s:
    print("ALREADY-PATCHED")
    sys.exit(0)
n = s.count(OLD)
if n != 1:
    print("REFUSED: якорная строка найдена %d раз (нужно ровно 1)" % n)
    sys.exit(1)
s = s.replace(OLD, NEW)
ast.parse(s)
open(P, "w").write(s)
print("PATCHED-OK")