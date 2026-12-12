#!/usr/bin/env python3 -I
# q2runtest.py — исполняет написанный моделью код. Использование: q2runtest.py <out.json> <utdir>
import json, re, subprocess, sys, os

outf, ut = sys.argv[1], sys.argv[2]
out = json.load(open(outf, encoding="utf-8"))
ans = out.get("answer") or ""
code = None
m = re.search(r"```(?:python)?\s*(.*?)```", ans, re.S)
if m:
    code = m.group(1)
else:
    i = ans.find("def is_strong_password")
    if i >= 0:
        code = ans[i:]
open(os.path.join(ut, "model_code.py"), "w", encoding="utf-8").write(code or "")

TEST = f'''
import sys; sys.path.insert(0, {ut!r})
from model_code import is_strong_password as f
CASES = [("short1A", False), ("ValidPass123", True), ("validpass123", False),
         ("VALIDPASS123", False), ("Valid Pass123", False), ("V1alidpw999x", True),
         ("", False), ("NoDigitsHereX", False), ("Abcdefg1Hi", True), ("Ab1", False)]
res = []
for pw, exp in CASES:
    try: res.append(bool(f(pw)) == exp)
    except Exception: res.append(False)
print("SCORE", sum(res), "/", len(res))
'''
try:
    r = subprocess.run([sys.executable, "-I", "-c", TEST], capture_output=True, text=True, timeout=30)
    raw = (r.stdout or "").strip()[:300] or (r.stderr or "").strip()[:300]
    passed = r.returncode == 0 and "SCORE 10 / 10" in (r.stdout or "")
    print(json.dumps({"pass": passed, "raw": raw, "code_extracted": bool(code)}, ensure_ascii=False))
except Exception as e:
    print(json.dumps({"pass": False, "raw": f"exec_fail: {e}", "code_extracted": bool(code)},
                     ensure_ascii=False))
