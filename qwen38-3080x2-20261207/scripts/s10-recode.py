#!/usr/bin/env python3
# s10-recode.py — offline reprocess of the cand battery code items with the fixed extractor
# (fence-less bare code + def-block concatenation). No GPU needed; re-reads saved responses.
import json, re, os, subprocess, sys

def code_blocks(text):
    blocks = [b.strip() for b in re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S) if b.strip()]
    if not blocks:
        t = text.strip()
        m = re.search(r"^(?:from |import |def |class |#)", t, re.M)
        return t[m.start():] if m else ""
    with_def = [b for b in blocks if re.search(r"^\s*(def|class)\s+\w+", b, re.M)]
    if with_def:
        return "\n\n".join(with_def)
    return max(blocks, key=len)

def run_code(code, extra="", timeout=60):
    path = "/tmp/s10-recode-run.py"
    with open(path, "w", encoding="utf-8") as f:
        f.write(code + "\n" + extra)
    p = subprocess.run([sys.executable, "-I", path], capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr)[-4000:]

D = "/root/qe-lab/results/s10/cand"

# item 04: merge_intervals (bare code reply)
t04 = open(os.path.join(D, "04_code_merge.txt"), encoding="utf-8").read()
code04 = code_blocks(t04)
open(os.path.join(D, "04_code_merge.py"), "w", encoding="utf-8").write(code04)
extra04 = '''
def _norm(rs): return sorted(tuple(x) for x in rs)
assert _norm(merge_intervals([])) == [], "empty"
assert _norm(merge_intervals([(1, 2), (2, 3)])) == [(1, 3)], "touching"
assert _norm(merge_intervals([(3, 4), (1, 2)])) == [(1, 2), (3, 4)], "unsorted disjoint"
assert _norm(merge_intervals([(1, 4), (2, 3)])) == [(1, 4)], "contained"
assert _norm(merge_intervals([(0, 1), (3, 4), (2, 3)])) == [(0, 1), (2, 4)], "chain merge"
print("EXTRA_ASSERTS_OK")
'''
rc1, out1 = run_code(code04)
rc2, out2 = run_code(code04, extra04)
ok04 = rc1 == 0 and rc2 == 0 and "EXTRA_ASSERTS_OK" in out2
print("04 code_merge:", "PASS" if ok04 else "FAIL", f"rc1={rc1} rc2={rc2}")
print("  out1 tail:", out1[-200:].replace(chr(10), " | "))
print("  out2 tail:", out2[-200:].replace(chr(10), " | "))

# item 05: find_first_duplicate fix (explanation + def blocks)
t05 = open(os.path.join(D, "05_code_debug.txt"), encoding="utf-8").read()
code05 = code_blocks(t05)
open(os.path.join(D, "05_code_debug.py"), "w", encoding="utf-8").write(code05)
extra05 = '''
print("T1:", find_first_duplicate([1, 2, 3, 2, 4]))
print("T2:", find_first_duplicate([1, 1, 2]))
print("T3:", find_first_duplicate([5, 4, 3]))
'''
rc, out = run_code(code05, extra05)
ok05 = rc == 0
print("05 code_debug:", "PASS" if ok05 else "FAIL", f"rc={rc}")
print("  out:", out[-300:].replace(chr(10), " | "))

# update summary.json
sp = os.path.join(D, "summary.json")
s = json.load(open(sp, encoding="utf-8"))
for it in s["items"]:
    if it["name"] == "code_merge":
        it["score"] = "PASS" if ok04 else "FAIL"
        it["detail"] = f"REPROCESSED fixed-extractor: model_asserts_rc={rc1} extra_rc={rc2}; out2={out2[-120:]!r}"
    if it["name"] == "code_debug":
        it["score"] = "PASS" if ok05 else "FAIL"
        it["detail"] = f"REPROCESSED fixed-extractor: rc={rc}; out={out[-160:]!r}"
s["totals"] = {"pass": sum(1 for i in s["items"] if i["score"] == "PASS"),
               "fail": sum(1 for i in s["items"] if i["score"] == "FAIL"),
               "error": sum(1 for i in s["items"] if i["score"] == "ERROR"),
               "subjective": sum(1 for i in s["items"] if i["score"] == "SUBJECTIVE")}
s["reprocessed"] = "code items re-extracted with fixed code_blocks (bare-code fallback + def-block concat)"
json.dump(s, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("summary.json updated:", s["totals"])