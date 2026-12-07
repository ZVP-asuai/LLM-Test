#!/usr/bin/env python3
"""ct131-smoke.py — быстрый smoke CT131: RU, reasoning off/xhigh, streaming,
tools, vision-заглушка. Против УЖЕ запущенного systemd-сервера (8085)."""
import json
import time
import urllib.request

BASE = "http://127.0.0.1:8085/v1"
MODEL = "qwen4-35b-a3b-qengine"


def post(payload, timeout=600):
    p = {"model": MODEL, "temperature": 0.0, "top_p": 1.0}
    p.update(payload)
    req = urllib.request.Request(
        BASE + "/chat/completions", data=json.dumps(p).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r), round(time.monotonic() - t0, 2)


def txt(q, effort, max_tokens=512):
    r, dt = post({"messages": [{"role": "user", "content": q}],
                  "max_tokens": max_tokens, "reasoning_effort": effort})
    c = r["choices"][0]
    m = c["message"]
    return (len(m.get("reasoning_content") or m.get("reasoning") or ""),
            (m.get("content") or "").strip()[:80], c.get("finish_reason"), dt)


print("1 RU xhigh:  ", txt("Что означает аббревиатура ПЛК? Ответь одним "
                           "предложением по-русски.", "xhigh"))
print("2 RU off:    ", txt("Что означает аббревиатура ПЛК? Ответь одним "
                           "предложением по-русски.", "off"))
print("3 code:      ", txt("Напиши на Python функцию celsius_to_fahrenheit(c) "
                           "и покажи вызов для 100.", "high", 400))

# 4 streaming
req = urllib.request.Request(
    BASE + "/chat/completions",
    data=json.dumps({"model": MODEL, "temperature": 0.0, "max_tokens": 64,
                     "reasoning_effort": "low", "stream": True,
                     "messages": [{"role": "user",
                                   "content": "Перечисли 3 цвета светофора по-русски через запятую."}]}).encode(),
    headers={"Content-Type": "application/json"})
n = 0
finish = None
t0 = time.monotonic()
ttft = None
with urllib.request.urlopen(req, timeout=300) as r:
    for raw in r:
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
        d = (c.get("choices") or [{}])[0]
        if d.get("finish_reason"):
            finish = d["finish_reason"]
        dd = d.get("delta") or {}
        if (dd.get("content") or dd.get("reasoning")) and ttft is None:
            ttft = round(time.monotonic() - t0, 3)
        n += 1
print("4 stream:    deltas=%s finish=%s ttft=%s" % (n, finish, ttft))

# 5 tools
r, dt = post({
    "messages": [{"role": "user",
                  "content": "Проверь статус оборудования asset=NSK-7."}],
    "max_tokens": 256, "reasoning_effort": "low",
    "tools": [{"type": "function", "function": {
        "name": "get_status", "description": "Статус оборудования",
        "parameters": {"type": "object", "properties": {
            "asset": {"type": "string"}}}}}]})
tc = (r["choices"][0]["message"].get("tool_calls") or [])
print("5 tools:     tool_calls=%s dt=%s" % (len(tc), dt))
print("SMOKE_DONE")
