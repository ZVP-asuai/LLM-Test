#!/usr/bin/env python3
"""qf_code_tests.py SOLUTION_PY — НЕЗАВИСИМЫЕ тесты normalize() по спецификации
code-small (детерминированы автором серии, не моделью). Модуль загружается как
"sol", поэтому self-проверки модели (if __name__ == "__main__") не исполняются.
Выход 0 = все тесты пройдены. Никаких внешних библиотек.
"""
import importlib.util
import sys

spec = importlib.util.spec_from_file_location("sol", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
f = m.normalize

FAILS = []


def chk(name, cond):
    if not cond:
        FAILS.append(name)


def call_ok(name, args, want):
    try:
        got = f(*args)
        chk(name, isinstance(got, (int, float)) and abs(got - want) < 1e-9)
    except Exception as e:
        FAILS.append("%s:%s" % (name, type(e).__name__))


def raises(name, args, exc):
    try:
        f(*args)
        FAILS.append("%s:no-raise" % name)
    except exc:
        pass
    except Exception as e:
        FAILS.append("%s:%s" % (name, type(e).__name__))


# типичные точки и перевод шкалы
call_ok("mid", (12, 4, 20, 0, 100), 50.0)
call_ok("lo-edge", (4, 4, 20, 0, 100), 0.0)
call_ok("hi-edge", (20, 4, 20, 0, 100), 100.0)
call_ok("offset-scale", (4, 4, 20, 10, 110), 10.0)
call_ok("offset-scale-hi", (20, 4, 20, 10, 110), 110.0)
call_ok("neg-range", (-12, -20, -4, 0, 100), 50.0)
# clamp
call_ok("clamp-low", (3, 4, 20, 0, 100), 0.0)
call_ok("clamp-high", (21, 4, 20, 0, 100), 100.0)
call_ok("clamp-far", (-99, 4, 20, 0, 100), 0.0)
# округление до 3 знаков (без половинных случаев)
call_ok("round3", (9, 4, 19, 0, 100), 33.333)
call_ok("round3b", (5, 4, 20, 0, 100), 6.25)
call_ok("round3c", (13, 4, 20, 0, 10), 5.625)
# float-входы
call_ok("floats", (12.0, 4.0, 20.0, 0.0, 100.0), 50.0)
# ValueError: hi<=lo, out_hi<=out_lo
raises("ve-eq-hi", (5, 10, 10, 0, 100), ValueError)
raises("ve-inv-hi", (5, 10, 4, 0, 100), ValueError)
raises("ve-eq-out", (5, 4, 20, 50, 50), ValueError)
raises("ve-inv-out", (5, 4, 20, 50, 10), ValueError)
# TypeError: нечисловые входы (raw строка/None, lo строка, out_lo None)
raises("te-raw-str", ("12", 4, 20, 0, 100), TypeError)
raises("te-raw-none", (None, 4, 20, 0, 100), TypeError)
raises("te-lo-str", (12, "4", 20, 0, 100), TypeError)
raises("te-out-none", (12, 4, 20, 0, None), TypeError)

print("INDEP_FAILS=%d" % len(FAILS))
if FAILS:
    print(",".join(FAILS))
sys.exit(1 if FAILS else 0)
