#!/usr/bin/env python3
"""qe_vision_fc_probe.py — зонды Vision и Function Calling (этап qe7).

Стартует СВОЙ сервер qe7-vision (--vision 1), ждёт готовности и выполняет:
V1. PNG (stdlib: белый фон 640x360, два красных квадрата, один синий круг) ->
    вопрос "сколько красных квадратов и какая фигура синяя?" — pass: "2" и
    "круг|circle" в видимом ответе; TTFT/total.
F1. tools=[set_temp(value:number)] c запросом "уставка 42.5" — pass: tool_calls
    с именем set_temp и значением 42.5 (числом или строкой).
Результаты — /root/qeopt/probe-vision-fc.json. Логи сервера — probe-vision.log.
"""
import base64
import io
import json
import struct
import subprocess
import sys
import time
import urllib.request
import zlib

ROOT = "/root/qeopt"
PORT = 8085


def png_bytes(w, h, rects, circles):
    px = bytearray(b"\xff" * (w * h * 3))

    def setpx(x, y, rgb):
        if 0 <= x < w and 0 <= y < h:
            i = (y * w + x) * 3
            px[i], px[i + 1], px[i + 2] = rgb

    for x0, y0, s, rgb in rects:
        for y in range(y0, min(h, y0 + s)):
            for x in range(x0, min(w, x0 + s)):
                setpx(x, y, rgb)
    for cx, cy, r, rgb in circles:
        for y in range(cy - r, cy + r + 1):
            for x in range(cx - r, cx + r + 1):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                    setpx(x, y, rgb)
    raw = b"".join(b"\x00" + px[y * w * 3:(y + 1) * w * 3] for y in range(h))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def post(payload, timeout=600):
    req = urllib.request.Request(
        "http://127.0.0.1:%d/v1/chat/completions" % PORT,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.load(r)
    return time.time() - t0, body


def main():
    png = png_bytes(640, 360,
                    [(80, 100, 90, (220, 30, 30)), (300, 60, 90, (220, 30, 30))],
                    [(480, 220, 55, (30, 60, 220))])
    open("/root/qeopt/probe-image.png", "wb").write(png)
    uri = "data:image/png;base64," + base64.b64encode(png).decode()
    eng = [e for e in json.load(open(ROOT + "/engines.json"))["engines"]
           if e["id"] == "qe7-vision"][0]
    subprocess.run(["bash", "-c", "pkill -f 'server/app[.]py' || true"])
    time.sleep(3)
    srv = subprocess.Popen(["bash", "-c", eng["start"]],
                           stdout=open(ROOT + "/probe-vision.log", "a"),
                           stderr=subprocess.STDOUT)
    out = {}
    try:
        t0 = time.time()
        while time.time() - t0 < 900:
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/v1/models" % PORT,
                                       timeout=3).read()
                break
            except Exception:
                time.sleep(5)
        else:
            raise SystemExit("vision server not ready")
        out["startup_s"] = round(time.time() - t0, 0)
        mid = (json.load(urllib.request.urlopen(
            "http://127.0.0.1:%d/v1/models" % PORT, timeout=5))
            ["data"][0]["id"])
        dt, body = post({"model": mid, "temperature": 0, "max_tokens": 512,
                         "messages": [{"role": "user", "content": [
                             {"type": "text",
                              "text": "Ответь КРАТКО на русском: сколько на "
                                      "изображении красных квадратов и какая "
                                      "фигура синяя? Числа пиши цифрой."},
                             {"type": "image_url",
                              "image_url": {"url": uri}}]}]})
        text = (body["choices"][0]["message"].get("content") or "")
        low = text.lower()
        out["vision"] = {"pass": ("2" in low) and ("круг" in low or "circle" in low),
                         "e2e_s": round(dt, 1), "answer": text[:200]}
        dt, body = post({"model": mid, "temperature": 0, "max_tokens": 1024,
                         "messages": [{"role": "user",
                                       "content": "Термостат ASU-204 требует "
                                       "установить уставку 42.5 градуса. Вызови "
                                       "инструмент set_temp с этим значением."}],
                         "tools": [{"type": "function", "function": {
                             "name": "set_temp",
                             "description": "Установить уставку температуры",
                             "parameters": {"type": "object", "properties": {
                                 "value": {"type": "number",
                                           "description": "Уставка, °C"}},
                                 "required": ["value"]}}}]}
         )
        msg = body["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        ok = False
        arg = None
        if calls:
            fn = calls[0].get("function", {})
            arg = json.loads(fn.get("arguments") or "{}").get("value")
            ok = fn.get("name") == "set_temp" and arg is not None and \
                abs(float(arg) - 42.5) < 1e-6
        out["fc"] = {"pass": ok, "tool": calls and calls[0]["function"]["name"],
                     "arg": arg, "e2e_s": round(dt, 1),
                     "content": (msg.get("content") or "")[:160]}
    finally:
        srv.terminate()
        time.sleep(4)
        subprocess.run(["bash", "-c", "pkill -f 'server/app[.]py' || true"])
    json.dump(out, open(ROOT + "/probe-vision-fc.json", "w"),
              ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
