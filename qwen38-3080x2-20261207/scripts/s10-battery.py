#!/usr/bin/env python3
# s10-battery.py — Stage 10 quality battery against a running QEngine server. stdlib only (+PIL for the vision image).
# Usage: python3 s10-battery.py --url http://127.0.0.1:8080/v1 --variant cand --outdir /root/qe-lab/results/s10/cand
# Each item: full response JSON -> <outdir>/NN_name.json, answer text -> <outdir>/NN_name.txt; scores -> summary.json.
# Objective items are auto-scored against expected answers; subjective ones are saved for human/agent review.
import json, os, re, sys, time, base64, io, argparse, subprocess, urllib.request

MODEL_NAME = "qwen3.8-flash-next-qengine"
PROMPTS = "/root/qe-lab/prompts/quality"

def chat(url, messages, max_tokens=2048, temperature=0.0, tools=None, timeout=1800):
    payload = {"model": MODEL_NAME, "messages": messages, "max_tokens": max_tokens,
               "temperature": temperature, "stream": False}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    req = urllib.request.Request(url + "/chat/completions",
                                 data=json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read().decode("utf-8"))
    return resp["choices"][0]["message"], resp

def read_prompt(name):
    with open(os.path.join(PROMPTS, name), encoding="utf-8") as f:
        return f.read()

def code_blocks(text):
    """Runnable code from a model reply. Fenced blocks: concatenate all blocks that define
    functions/classes (explanation replies mix bug-fragment snippets with the real fix; picking
    only the longest would grab the wrong one). No fences: bare-code reply (starts at the first
    import/def/class/comment line)."""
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
    """Run model code (+ optional extra asserts/calls) in isolated mode; return (rc, out)."""
    path = "/tmp/s10-code-run.py"
    with open(path, "w", encoding="utf-8") as f:
        f.write(code + "\n" + extra)
    p = subprocess.run([sys.executable, "-I", path], capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr)[-4000:]

def make_vision_image(path):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (512, 512), "white")
    d = ImageDraw.Draw(img)
    d.ellipse((80, 200, 240, 360), fill=(220, 30, 30))     # red circle, left
    d.rectangle((300, 200, 460, 360), fill=(30, 60, 220))  # blue square, right
    img.save(path, format="PNG")
    return path

WEATHER_TOOL = [{"type": "function", "function": {
    "name": "get_weather",
    "description": "Получить текущую погоду в городе",
    "parameters": {"type": "object",
                   "properties": {"city": {"type": "string", "description": "Название города"},
                                  "units": {"type": "string", "enum": ["celsius", "fahrenheit"]}},
                   "required": ["city"]}}}]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    summary = {"variant": args.variant, "url": args.url, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "items": []}

    def save(idx, name, msg, resp=None):
        txt = (msg.get("content") or "")
        with open(os.path.join(args.outdir, f"{idx:02d}_{name}.txt"), "w", encoding="utf-8") as f:
            f.write(txt)
        rc = msg.get("reasoning_content")
        if rc:
            with open(os.path.join(args.outdir, f"{idx:02d}_{name}.reasoning.txt"), "w", encoding="utf-8") as f:
                f.write(rc)
        if resp is not None:
            with open(os.path.join(args.outdir, f"{idx:02d}_{name}.json"), "w", encoding="utf-8") as f:
                json.dump(resp, f, ensure_ascii=False, indent=1)

    def record(idx, name, score, detail=""):
        summary["items"].append({"idx": idx, "name": name, "score": score, "detail": detail})
        print(f"[{idx:02d}] {name}: {score} {detail}", flush=True)

    def ask(idx, name, prompt, max_tokens=2048, tools=None):
        msgs = [{"role": "user", "content": prompt}]
        t0 = time.monotonic()
        msg, resp = chat(args.url, msgs, max_tokens=max_tokens, tools=tools)
        save(idx, name, msg, resp)
        return msg, time.monotonic() - t0

    # 01 Russian grammar/style (subjective)
    try:
        m, dt = ask(1, "ru_grammar", read_prompt("q_ru_grammar.txt"), 2048)
        record(1, "ru_grammar", "SUBJECTIVE", f"{len(m.get('content') or '')} chars, {dt:.0f}s")
    except Exception as e:
        record(1, "ru_grammar", "ERROR", str(e)[:200])

    # 02 reasoning: math trick (All but 9 ran away -> 9)
    try:
        m, dt = ask(2, "reason_math", read_prompt("q_reason_math.txt"), 4096)
        c = m.get("content") or ""
        mm = re.search(r"ОТВЕТ:\s*(-?\d+)", c)
        ok = bool(mm) and mm.group(1) == "9"
        record(2, "reason_math", "PASS" if ok else "FAIL", f"answer={mm.group(1) if mm else '?'} expect=9, {dt:.0f}s")
    except Exception as e:
        record(2, "reason_math", "ERROR", str(e)[:200])

    # 03 reasoning: logic (Anna not 1st, Boris not 3rd, Vera strictly between -> Anna-3 Boris-1 Vera-2)
    try:
        m, dt = ask(3, "reason_logic", read_prompt("q_reason_logic.txt"), 4096)
        c = m.get("content") or ""
        ga = re.search(r"Анна\D{0,6}(\d)", c); gb = re.search(r"Борис\D{0,6}(\d)", c); gv = re.search(r"Вера\D{0,6}(\d)", c)
        got = (ga.group(1) if ga else "?", gb.group(1) if gb else "?", gv.group(1) if gv else "?")
        ok = got == ("3", "1", "2")
        record(3, "reason_logic", "PASS" if ok else "FAIL", f"answer={got} expect=('3','1','2'), {dt:.0f}s")
    except Exception as e:
        record(3, "reason_logic", "ERROR", str(e)[:200])

    # 04 code: merge_intervals (+ run model asserts + own extra asserts)
    try:
        m, dt = ask(4, "code_merge", read_prompt("q_code_python.txt"), 4096)
        code = code_blocks(m.get("content") or "")
        extra = '''
def _norm(rs): return sorted(tuple(x) for x in rs)
assert _norm(merge_intervals([])) == [], "empty"
assert _norm(merge_intervals([(1, 2), (2, 3)])) == [(1, 3)], "touching"
assert _norm(merge_intervals([(3, 4), (1, 2)])) == [(1, 2), (3, 4)], "unsorted disjoint"
assert _norm(merge_intervals([(1, 4), (2, 3)])) == [(1, 4)], "contained"
assert _norm(merge_intervals([(0, 1), (3, 4), (2, 3)])) == [(0, 1), (2, 4)], "chain merge"
print("EXTRA_ASSERTS_OK")
'''
        with open(os.path.join(args.outdir, "04_code_merge.py"), "w", encoding="utf-8") as f:
            f.write(code)
        try:
            rc1, out1 = run_code(code)
            rc2, out2 = run_code(code, extra)
            ok = rc1 == 0 and rc2 == 0 and "EXTRA_ASSERTS_OK" in out2
            record(4, "code_merge", "PASS" if ok else "FAIL",
                   f"model_asserts_rc={rc1} extra_rc={rc2}, {dt:.0f}s; out2={out2[-160:]!r}")
        except subprocess.TimeoutExpired:
            record(4, "code_merge", "FAIL", "code run timeout")
    except Exception as e:
        record(4, "code_merge", "ERROR", str(e)[:200])

    # 05 code: find_first_duplicate bugfix (smoke: must run; correctness reviewed manually)
    try:
        m, dt = ask(5, "code_debug", read_prompt("q_code_debug.txt"), 4096)
        code = code_blocks(m.get("content") or "")
        extra = '''
print("T1:", find_first_duplicate([1, 2, 3, 2, 4]))
print("T2:", find_first_duplicate([1, 1, 2]))
print("T3:", find_first_duplicate([5, 4, 3]))
'''
        with open(os.path.join(args.outdir, "05_code_debug.py"), "w", encoding="utf-8") as f:
            f.write(code)
        try:
            rc, out = run_code(code, extra)
            record(5, "code_debug", "PASS" if rc == 0 else "FAIL", f"rc={rc}, {dt:.0f}s; out={out[-200:]!r}")
        except subprocess.TimeoutExpired:
            record(5, "code_debug", "FAIL", "code run timeout")
    except Exception as e:
        record(5, "code_debug", "ERROR", str(e)[:200])

    # 06 technical explanation (subjective)
    try:
        m, dt = ask(6, "tech_kv", read_prompt("q_tech_kv.txt"), 2048)
        record(6, "tech_kv", "SUBJECTIVE", f"{len(m.get('content') or '')} chars, {dt:.0f}s")
    except Exception as e:
        record(6, "tech_kv", "ERROR", str(e)[:200])

    # 07 needle short context (лиса)
    try:
        m, dt = ask(7, "needle_short", read_prompt("q_needle_context.txt"), 2048)
        c = (m.get("content") or "").lower()
        mm = re.search(r"ответ:\s*(\S+)", c)
        ok = bool(mm) and "лис" in mm.group(1)
        record(7, "needle_short", "PASS" if ok else "FAIL", f"answer={mm.group(1) if mm else '?'} expect~лис, {dt:.0f}s")
    except Exception as e:
        record(7, "needle_short", "ERROR", str(e)[:200])

    # 08 needle long context 148K chars (ЛИСА / МЕДЬ / ОРБИТА)
    try:
        m, dt = ask(8, "needle_long", read_prompt("/root/qe-lab/prompts/q_needle_long.txt"), 2048)
        c = (m.get("content") or "").lower()
        mm = re.findall(r"ответ:\s*([^\n]+)", c)
        ans = mm[-1] if mm else ""
        parts = [p.strip() for p in ans.split(",")]
        ok = len(parts) >= 3 and any("лис" in p for p in parts[:1]) and any("мед" in p for p in parts[1:2]) and any("орбит" in p for p in parts[2:])
        # lenient: also accept if all three needles appear anywhere in the answer line
        ok2 = ("лис" in ans) and ("мед" in ans) and ("орбит" in ans)
        record(8, "needle_long", "PASS" if (ok or ok2) else "FAIL", f"answer={ans[:120]!r}, {dt:.0f}s")
    except Exception as e:
        record(8, "needle_long", "ERROR", str(e)[:200])

    # 09 vision: red circle + blue square on white
    try:
        img_path = os.path.join(args.outdir, "vision_test.png")
        make_vision_image(img_path)
        with open(img_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        content = [
            {"type": "text", "text": "Опиши изображение. Сколько геометрических фигур на нём? Назови цвет и форму каждой фигуры."},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ]
        t0 = time.monotonic()
        msg, resp = chat(args.url, [{"role": "user", "content": content}], max_tokens=2048)
        save(9, "vision", msg, resp)
        c = (msg.get("content") or "").lower()
        ok = (("2" in c) or ("две" in c)) and ("красн" in c) and ("син" in c or "голуб" in c) \
             and ("круг" in c or "окруж" in c or "шар" in c) and ("квадрат" in c)
        record(9, "vision", "PASS" if ok else "FAIL", f"answer={c[:160]!r}, {time.monotonic()-t0:.0f}s")
    except Exception as e:
        record(9, "vision", "ERROR", str(e)[:200])

    # 10 function calling: get_weather(Москва)
    try:
        m, dt = ask(10, "tool_call", "Какая сейчас погода в Москве? Ответь через вызов инструмента.",
                    1024, tools=WEATHER_TOOL)
        tcs = m.get("tool_calls") or []
        ok = False; detail = "no tool_calls"
        if tcs:
            fn = tcs[0].get("function", {})
            name = fn.get("name"); a = (fn.get("arguments") or "").lower()
            ok = name == "get_weather" and "оскв" in a
            detail = f"name={name} args={fn.get('arguments')!r}, {dt:.0f}s"
        record(10, "tool_call", "PASS" if ok else "FAIL", detail[:200])
    except Exception as e:
        record(10, "tool_call", "ERROR", str(e)[:200])

    # 11 long dialog: name Anna from Kazan -> letter count -> city recall
    try:
        hist = []
        t0 = time.monotonic()
        hist.append({"role": "user", "content": "Привет! Меня зовут Анна, я из Казани. Запомни это, пожалуйста."})
        m1, _ = chat(args.url, list(hist), max_tokens=1024); save(11, "dialog_t1", m1)
        hist.append({"role": "assistant", "content": m1.get("content") or ""})
        hist.append({"role": "user", "content": "Сколько букв в моём имени? Ответь только числом."})
        m2, _ = chat(args.url, list(hist), max_tokens=1024); save(11, "dialog_t2", m2)
        c2 = (m2.get("content") or "").lower()
        hist.append({"role": "assistant", "content": m2.get("content") or ""})
        hist.append({"role": "user", "content": "Из какого города я? Ответь одним словом."})
        m3, _ = chat(args.url, list(hist), max_tokens=1024); save(11, "dialog_t3", m3)
        c3 = (m3.get("content") or "").lower()
        ok2 = ("4" in c2) or ("четыре" in c2)
        ok3 = "казан" in c3
        record(11, "long_dialog", "PASS" if (ok2 and ok3) else "FAIL",
               f"t2={c2[:60]!r} t3={c3[:60]!r}, {time.monotonic()-t0:.0f}s")
    except Exception as e:
        record(11, "long_dialog", "ERROR", str(e)[:200])

    summary["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    n_pass = sum(1 for i in summary["items"] if i["score"] == "PASS")
    n_fail = sum(1 for i in summary["items"] if i["score"] == "FAIL")
    n_err = sum(1 for i in summary["items"] if i["score"] == "ERROR")
    summary["totals"] = {"pass": n_pass, "fail": n_fail, "error": n_err,
                         "subjective": sum(1 for i in summary["items"] if i["score"] == "SUBJECTIVE")}
    with open(os.path.join(args.outdir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(f"S10_BATTERY_DONE variant={args.variant} pass={n_pass} fail={n_fail} error={n_err}")

if __name__ == "__main__":
    main()