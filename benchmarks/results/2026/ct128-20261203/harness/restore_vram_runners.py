"""Восстанавливает точные версии run_vram.py, которыми выполнялись прогоны VRAM (проверка по SHA-256)."""
import hashlib
import sys
from pathlib import Path

CUR = Path(sys.argv[1])          # текущая версия (regex исправлён, wait_idle добавлен)
OUT = Path(sys.argv[2])
src = CUR.read_bytes().decode('utf-8')
print('current', hashlib.sha256(src.encode()).hexdigest()[:16], 'CRLF' if '\r' in src else 'LF')
fixed = "m = re.search(r'GPU UUID\\s*:\\s*(\\S+)', line)"
buggy = "m = re.search(r'GPU UUID:\\s+(\\S+)', line)"
assert fixed in src
slot1 = src.replace(fixed, buggy)
(OUT / 'slot1' / 'run_vram.py').write_bytes(slot1.encode('utf-8'))
print('slot1 version', hashlib.sha256(slot1.encode()).hexdigest()[:16], 'expected 2ef5007ae62fac58')
a, b = slot1.index('def wait_idle(max_s=300):'), slot1.index('def sha256(path):')
run1 = slot1[:a] + slot1[b:]
for old, new in (("    info = cooldown(uuid, COOL_C, 300)\n    idle = wait_idle()\n", "    info = cooldown(uuid, COOL_C, 300)\n"),
                 ("'cooldown': info, 'wait_idle': idle,", "'cooldown': info,"),
                 ("open(LAB / 'gpu.lock', 'a')", "open(LAB / 'gpu.lock', 'w')"),
                 ("legacy_lock = legacy.open('a')", "legacy_lock = legacy.open('w')")):
    assert old in run1, old
    run1 = run1.replace(old, new)
(OUT / 'run1' / 'run_vram.py').write_bytes(run1.encode('utf-8'))
print('run1 version', hashlib.sha256(run1.encode()).hexdigest()[:16], 'expected 18d362d49f3b11a4')
