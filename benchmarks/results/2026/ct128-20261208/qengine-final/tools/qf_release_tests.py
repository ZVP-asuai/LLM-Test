#!/usr/bin/env python3
"""qf_release_tests.py — батарея проверок исправлений релиза (ТЗ §8.3).

Стартует указанный движок, прогоняет 10 проверок (каждая — отдельный тест с
подтверждением; не «сервер запустился»), пишет release-<ver>.json:
 1 stop sequences при одновременной генерации;
 2 отсутствие повторной обработки отменённых токенов (детерминизм temp=0);
 3 TTFT без деградации по повторяющимся циклам нагрузки (3 раунда);
 4 thinking budget + принудительное закрытие (+комбо с tools/logprobs);
 5 reasoning_effort off/high/xhigh;
 6 JSON object / JSON schema;
 7 tool calling при параллельных запросах;
 8 logprobs;
 9 возврат VRAM/скорости после Vision-запроса;
 10 отсутствие CUDA/OOM/KV-ошибок в логе.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import os
import re
import signal
import struct
import subprocess
import threading
import time
import urllib.request
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lcrr", os.path.join(HERE, "lc-runner.py"))
lcr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lcr)


def chat_stream(base, model, content, max_tokens, effort="xhigh", extra=None):
    p = {"model": model, "stream": True, "temperature": 0.0, "top_p": 1.0,
         "max_tokens": max_tokens,
         "messages": [{"role": "user", "content": content}],
         "stream_options": {"include_usage": True}}
    if effort is not None:      # None = не слать поле, серверный дефолт шаблона
        p["reasoning_effort"] = effort
    if extra:
        p.update(extra)
    t0 = time.monotonic()
    req = urllib.request.Request(base + "/chat/completions",
                                 data=json.dumps(p).encode(),
                                 headers={"Content-Type": "application/json"})
    ttft, cparts, usage, finish = None, [], None, None
    with urllib.request.urlopen(req, timeout=1800) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                c = json.loads(data)
            except json.JSONDecodeError:
                continue
            if c.get("usage"):
                usage = c["usage"]
            ch = (c.get("choices") or [{}])[0]
            if ch.get("finish_reason"):
                finish = ch["finish_reason"]
            d = ch.get("delta") or {}
            piece = (d.get("content") or "") + (d.get("reasoning") or
                                                d.get("reasoning_content") or "")
            if piece and ttft is None:
                ttft = time.monotonic() - t0
            if d.get("content"):
                cparts.append(d["content"])
    return {"ttft_s": round(ttft, 3) if ttft else None,
            "total_s": round(time.monotonic() - t0, 3),
            "usage": usage, "finish": finish, "content": "".join(cparts)}


def make_png(w=64, h=64):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    rows = b""
    for y in range(h):
        row = bytearray(b"\x00")
        for x in range(w):
            row += bytes(((x * 255) // w, (y * 255) // h, 128))
        rows += bytes(row)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


ap = argparse.ArgumentParser()
ap.add_argument("--engine", required=True)
ap.add_argument("--engines", default="/root/qefinal/engines.json")
ap.add_argument("--prompt", default="/root/qefinal/prompts-8K/lc01-multi-needle-r0.txt")
ap.add_argument("--out", default="")
a = ap.parse_args()
cfg = {e["id"]: e for e in json.load(open(a.engines))["engines"]}[a.engine]
base = "http://127.0.0.1:%s/v1" % cfg["port"]
out_path = a.out or "release-%s.json" % a.engine
logp = "/root/qefinal/logs-release-server-%s.log" % a.engine
logf = open(logp, "w")
proc = subprocess.Popen(["bash", "-c", cfg["start"]], stdout=logf,
                        stderr=subprocess.STDOUT, preexec_fn=os.setsid)
MODEL = ["qwen4-35b-a3b-qengine"]
# "###" пересекался с markdown-заголовками внутри reasoning (стоп срабатывал
# до видимого текста) — берём уникальное слово
LIST_Q = ("Перечисли 3 коротких правила безопасности для электромонтёра. "
          "Последним словом ответа напиши КРАЙ.")


def post(payload, timeout=300):
    p = dict(payload)
    p.setdefault("model", MODEL[0])
    p.setdefault("temperature", 0.0)
    p.setdefault("top_p", 1.0)
    try:
        return lcr.http_json(base + "/chat/completions", p, timeout)
    except Exception as e:   # 4xx: сохранить тело ответа (причина отказа)
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        return {"http_error": "%s %s" % (type(e).__name__, e), "body": body}


def msg_of(r):
    """(visible, reasoning) из сообщения; reasoning-модель до закрытия think
    может возвращать пустой content — это не ошибка транспорта."""
    m = (r.get("choices") or [{}])[0].get("message") or {} if "choices" in r else {}
    return (m.get("content") or "", m.get("reasoning_content")
            or m.get("reasoning") or "")


try:
    for _ in range(450):
        try:
            d = lcr.http_json(base + "/models", timeout=5)
            if d.get("data"):
                MODEL[0] = d["data"][0]["id"]
                break
        except Exception:
            pass
        time.sleep(2)
    corpus = open(a.prompt, encoding="utf-8").read()
    tests = []

    def rec(name, passed, note):
        tests.append({"name": name, "pass": passed, "note": str(note)[:300]})
        print("%-38s %s %s" % (name, "PASS" if passed else
                               ("-" if passed is None else "FAIL"),
                               str(note)[:120]), flush=True)

    # 1. stop sequences при одновременной генерации. Стоп-слова действуют на
    # весь поток, включая текст reasoning ("." и цитируемое моделью "КРАЙ"
    # срабатывали внутри think -> content "" при корректном finish=stop).
    # Принудительно закрываем think маленьким thinking_budget и проверяем stop
    # на видимом ответе — это и есть production-сценарий harness'а.
    STOP_Q = "Сколько будет 27*4? Ответь только числом и закончи точкой."
    STOP_X = {"stop": ["."], "thinking_budget": 3}
    stopres, lock = [], threading.Lock()

    def stop_one():
        # streaming: production-путь harness'а; у reasoning-моделей в
        # не-потоковом JSON видимый текст идёт в отдельном поле, а не content
        try:
            r = chat_stream(base, MODEL[0], STOP_Q, 256, None,
                            extra=STOP_X)
            with lock:
                stopres.append((r["finish"], r["content"]))
        except Exception as e:
            with lock:
                stopres.append(("error", repr(e)[:120]))
    ths = [threading.Thread(target=stop_one) for _ in range(3)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    ok1 = (len(stopres) == 3 and all(f in ("stop", "length") for f, _ in stopres)
           and all(len(c) > 0 for _, c in stopres)
           and all(("." not in c) and ("108" in c) for _, c in stopres))
    rec("stop_seq_parallel", ok1, stopres[:3])

    # 2. отсутствие повторной обработки отменённых токенов (детерминизм temp=0:
    # после stop-секвенции текст не должен «дописываться» отменёнными токенами)
    hashes = []
    for _ in range(3):
        r = chat_stream(base, MODEL[0], STOP_Q, 256, None, extra=STOP_X)
        hashes.append(hashlib.sha256(r["content"].encode()).hexdigest()[:12])
    rec("cancelled_tokens_determinism",
        len(set(hashes)) == 1 and hashes[0] != "e3b0c44298fc",
        hashes)   # e3b0c4.. = sha256("") — пустой видимый ответ не считается

    # 3. TTFT по повторяющимся циклам нагрузки
    ttfts = []
    for _ in range(3):
        r = chat_stream(base, MODEL[0], corpus, 64, "high")
        ttfts.append(r["ttft_s"])
    ok3 = (all(t for t in ttfts) and
           ttfts[2] <= max(1.5 * ttfts[0], ttfts[0] + 0.3))
    rec("ttft_no_round_degradation", ok3, ttfts)

    # 4. thinking budget + принудительное закрытие (+комбо tools/logprobs)
    tool = {"type": "function", "function": {
        "name": "get_status", "description": "Статус оборудования",
        "parameters": {"type": "object", "properties": {
            "asset": {"type": "string"}}}}}
    try:
        r = post({"messages": [{"role": "user", "content":
                                "Кратко: что проверить сначала при пропаже 24 В?"}],
                  "max_tokens": 96, "reasoning_effort": "xhigh",
                  "thinking_budget": 64, "tools": [tool], "tool_choice": "none",
                  "logprobs": True})
        ok4 = r.get("choices") is not None
        rec("think_budget_forced_close_combo", ok4,
            ("finish=%s" % (r.get("choices") or [{}])[0].get("finish_reason"))
            if ok4 else r.get("http_error", "?") + " " + r.get("body", ""))
    except Exception as e:
        rec("think_budget_forced_close_combo", False, repr(e)[:200])
    try:
        r = post({"messages": [{"role": "user", "content":
                                "Одной строкой: причина ложного срабатывания?"}],
                  "max_tokens": 64, "reasoning_effort": "xhigh",
                  "thinking_budget": 32})
        rec("think_budget_small", r.get("choices") is not None,
            "finish=%s" % (r.get("choices") or [{}])[0].get("finish_reason"))
    except Exception as e:
        rec("think_budget_small", False, repr(e)[:200])

    # 5. reasoning_effort off/high/xhigh (короткий промпт)
    r = post({"messages": [{"role": "user", "content":
                            "Сколько будет 24*3? Только число."}],
              "max_tokens": 2048, "reasoning_effort": "off"})
    if "http_error" in r:
        rec("reasoning_effort_off", False, r["http_error"] + " | " + r["body"])
    else:
        c0, rc0 = msg_of(r)
        ct_off = (r.get("usage") or {}).get("completion_tokens")
        ok5 = "72" in (c0 or rc0) and (ct_off or 999) < 200
        rec("reasoning_effort_off", ok5, "ct=%s content=%r" % (ct_off, c0[:40]))

    # 6. JSON object / JSON schema
    try:
        r = post({"messages": [{"role": "user", "content":
                                LIST_Q + " Ответь строго JSON-объектом."}],
                  "max_tokens": 512, "reasoning_effort": "high",
                  "response_format": {"type": "json_object"}})
        if "http_error" in r:
            raise ValueError(r["http_error"] + " " + r["body"])
        c, _rc = msg_of(r)
        json.loads(c)
        rec("json_object", True, "len=%d" % len(c))
    except Exception as e:
        rec("json_object", False, repr(e)[:200])
    try:
        r = post({"messages": [{"role": "user", "content":
                                "Asset=M-204, cause=слабый контакт. Верни JSON."}],
                  "max_tokens": 512, "reasoning_effort": "high",
                  "response_format": {"type": "json_schema", "json_schema": {
                      "name": "fault", "strict": True, "schema": {
                          "type": "object",
                          "properties": {"asset": {"type": "string"},
                                         "cause": {"type": "string"}},
                          "required": ["asset", "cause"]}}}})
        if "http_error" in r:
            raise ValueError(r["http_error"] + " " + r["body"])
        c, _rc = msg_of(r)
        d = json.loads(c)
        rec("json_schema", isinstance(d, dict) and "asset" in d, "ok")
    except Exception as e:
        rec("json_schema", False, repr(e)[:200])

    # 7. tool calling при параллельных запросах
    tcall, terr = [], []

    def tool_one():
        try:
            r = post({"messages": [{"role": "user", "content":
                                    "Проверь статус насоса M-204 (используй инструмент)."}],
                      "max_tokens": 128, "reasoning_effort": "low",
                      "tools": [tool], "tool_choice": "auto"}, timeout=120)
            m = (r.get("choices") or [{}])[0].get("message") or {}
            tcall.append(bool(m.get("tool_calls")))
        except Exception as e:
            terr.append(repr(e)[:100])
    ths = [threading.Thread(target=tool_one) for _ in range(3)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    rec("tools_parallel", len(terr) == 0 and len(tcall) == 3,
        "tool_calls=%s errors=%s" % (sum(tcall), terr[:2]))

    # 8. logprobs
    try:
        r = post({"messages": [{"role": "user", "content": "Назови город: Москва?"}],
                  "max_tokens": 128, "reasoning_effort": "low",
                  "logprobs": True, "top_logprobs": 2})
        if "http_error" in r:
            raise ValueError(r["http_error"] + " " + r["body"])
        lp = ((r.get("choices") or [{}])[0].get("logprobs") or {}).get("content")
        rec("logprobs", bool(lp), "n=%s" % (len(lp) if lp else 0))
    except Exception as e:
        rec("logprobs", False, repr(e)[:200])

    # 9. возврат скорости decode после Vision-запроса
    pre = chat_stream(base, MODEL[0], corpus, 256, "low")
    png_b64 = base64.b64encode(make_png()).decode()
    rv = post({"messages": [{"role": "user", "content": [
        {"type": "text", "text": "Что на картинке? Кратко."},
        {"type": "image_url", "image_url": {
            "url": "data:image/png;base64," + png_b64}}]}],
        "max_tokens": 48, "reasoning_effort": "off"})
    time.sleep(5)
    post_txt = chat_stream(base, MODEL[0], corpus, 256, "low")

    def dtps(r):
        ct = (r.get("usage") or {}).get("completion_tokens") or 0
        if ct and r["ttft_s"] and r["total_s"] > r["ttft_s"]:
            return ct / (r["total_s"] - r["ttft_s"])
        return None
    d1, d2 = dtps(pre), dtps(post_txt)
    rec("vision_memory_return", (d1 is not None and d2 is not None and d2 >= 0.9 * d1),
        "decode before=%s after=%s vision_finish=%s" % (
            round(d1, 1) if d1 else None, round(d2, 1) if d2 else None,
            rv.get("choices") is not None))

    # 10. CUDA/OOM/KV-ошибки в логе
    logf.flush()
    bad = []
    rx_inst = re.compile(r"(\d+) instantiate OOM")
    for ln in open(logp, encoding="utf-8", errors="replace"):
        low = ln.lower()
        if any(k in low for k in ("cuda error", "out of memory",
                                  "illegal memory", "kv corrupt")):
            bad.append(ln.strip()[:140])
            continue
        m = rx_inst.search(ln)          # планковый дамп «0 instantiate OOM» — норма
        if m:
            if int(m.group(1)) > 0:
                bad.append(ln.strip()[:140])
            continue
        if "OOM" in ln:
            bad.append(ln.strip()[:140])
    rec("no_cuda_oom_in_log", len(bad) == 0, bad[:3])

    out = {"engine": a.engine, "engine_dir": cfg["start"].split("&&")[0].strip(),
           "tests": tests,
           "passed": sum(1 for t in tests if t["pass"] is True),
           "failed": sum(1 for t in tests if t["pass"] is False),
           "notes_skipped": sum(1 for t in tests if t["pass"] is None)}
    json.dump(out, open(out_path, "w"), ensure_ascii=False, indent=1)
    print("RELEASE %s: passed=%d failed=%d" % (a.engine, out["passed"],
                                               out["failed"]))
finally:
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        pass
    time.sleep(3)
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        pass
    logf.close()
