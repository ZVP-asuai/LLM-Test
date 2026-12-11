#!/usr/bin/env python3
"""patch_p2p.py — добавить в q4_bench.py ветку диспетчера battery для sweep-имён p2p*,
чтобы прогонять battery_matrix с произвольным тегом (p2pauto / p2phost) для A/B-теста
коммуникационного пути P2P vs host. Идемпотентно, с проверкой якоря и ast.parse."""
import ast, sys

p = "/root/q4lab/q4_bench.py"
s = open(p, encoding="utf-8").read()

if 'a.sweep.startswith("p2p")' in s:
    print("ALREADY-PATCHED")
    sys.exit(0)

old = '                else:\n                    raise Setup("unknown sweep " + a.sweep)'
new = ('                elif a.sweep.startswith("p2p"):\n'
       '                    battery_matrix(a.pl, tele, a.sweep, ctxs)\n'
       '                else:\n'
       '                    raise Setup("unknown sweep " + a.sweep)')

cnt = s.count(old)
if cnt != 1:
    print(f"ANCHOR-FAIL count={cnt}")
    sys.exit(1)

s = s.replace(old, new)
ast.parse(s)
open(p, "w", encoding="utf-8").write(s)
print("PATCHED-OK")