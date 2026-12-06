import sys
sys.path.insert(0, "tools")
import lc_scorer as s
GOOD = ('```python\n'
        'def normalize(raw, lo, hi, out_lo, out_hi):\n'
        '    if not isinstance(raw, (int, float)) or isinstance(raw, bool):\n'
        '        raise TypeError("raw")\n'
        '    if hi <= lo or out_hi <= out_lo:\n'
        '        raise ValueError("range")\n'
        '    v = min(max(raw, lo), hi)\n'
        '    return round((v - lo) / (hi - lo) * (out_hi - out_lo) + out_lo, 3)\n'
        'if __name__ == "__main__":\n'
        '    assert normalize(12, 4, 20, 0, 100) == 50.0\n'
        '    assert normalize(2, 4, 20, 0, 100) == 0.0\n'
        '    assert normalize(25, 4, 20, 0, 100) == 100.0\n'
        '    try:\n        normalize(1, 5, 5, 0, 1)\n        raise AssertionError("no VE")\n'
        '    except ValueError:\n        pass\n'
        '    try:\n        normalize("x", 4, 20, 0, 100)\n        raise AssertionError("no TE")\n'
        '    except TypeError:\n        pass\n'
        '    print("OK")\n```')
BAD = '```python\nif __name__ == "__main__":\n    assert 1 == 2\n```'
EMPTY = "Готово, без кода."
fail = 0
for name, txt, want in (("good", GOOD, True), ("bad", BAD, False), ("empty", EMPTY, False)):
    r = s.score_task("code-small", txt)
    ok = bool(r.get("pass")) == want
    fail += not ok
    print(name, "pass=%s" % r.get("pass"), "expect=%s" % want, "OK" if ok else "MISMATCH", r.get("stderr_tail", "")[:120])
sys.exit(1 if fail else 0)
