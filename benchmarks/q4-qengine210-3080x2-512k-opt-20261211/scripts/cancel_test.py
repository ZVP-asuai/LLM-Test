#!/usr/bin/env python3
# cancel_test.py -- останавливает ли QEngine decode при обрыве HTTP-соединения клиентом?
# Сигнал: мощность GPU после обрыва (простой ~95-100 Вт против генерации ~250 Вт).
# Если мощность падает ниже 150 Вт за пару секунд -- decode остановлен (хорошо).
# Если держится выше ~14 с (пока не досчитает 4096 токенов) -- decode продолжается (тратит GPU впустую).
import json, time, subprocess, urllib.request

BASE = "http://127.0.0.1:8085"
MODEL = "qwen4-35b-a3b-qengine"
PROMPT = "Объясни максимально подробно и длинно, как устроен большой языковой модель, шаг за шагом, без кратких выводов."
MAXTOK = 4096
ABORT_AFTER = 150
MONITOR_S = 30
IDLE_W = 150.0

def gpu_lines():
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=power.draw,utilization.gpu,memory.used",
         "--format=csv,noheader,nounits"], text=True)
    return [x.strip() for x in out.strip().split("\n") if x.strip()]

def max_power():
    ps = []
    for ln in gpu_lines():
        try:
            ps.append(float(ln.split(",")[0].strip()))
        except Exception:
            pass
    return max(ps) if ps else -1.0

def mem_used_max():
    ms = []
    for ln in gpu_lines():
        try:
            ms.append(int(ln.split(",")[2].strip()))
        except Exception:
            pass
    return max(ms) if ms else -1

def stream_and_abort():
    payload = {"model": MODEL,
               "messages": [{"role": "user", "content": PROMPT}],
               "max_tokens": MAXTOK, "stream": True}
    req = urllib.request.Request(BASE + "/v1/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    tokens = 0
    t0 = time.time()
    try:
        resp = urllib.request.urlopen(req, timeout=60)
        for raw in resp:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                return tokens, "finished", time.time() - t0
            try:
                chunk = json.loads(body)
            except Exception:
                continue
            ch = (chunk.get("choices") or [{}])[0]
            delta = ch.get("delta", {}) or {}
            if delta.get("content") or delta.get("reasoning"):
                tokens += 1
            if tokens >= ABORT_AFTER:
                resp.close()
                return tokens, "aborted", time.time() - t0
        return tokens, "eof", time.time() - t0
    except Exception as e:
        return tokens, "error:" + repr(e)[:90], time.time() - t0

print("=== cancel test start", time.strftime("%H:%M:%S"), "===")
print("baseline idle:", gpu_lines())
base_mem = mem_used_max()
verdicts = []
for trial in range(1, 4):
    print("--- trial %d ---" % trial)
    toks, status, dt = stream_and_abort()
    print("  status=%s tokens=%d in %.1fs" % (status, toks, dt))
    if status != "aborted":
        print("  (не удалось оборвать на 150 токенах; пробел)")
        continue
    dropped = None
    for i in range(MONITOR_S // 2):
        time.sleep(2)
        mp = max_power()
        print("  t+%02ds: maxP=%.0f W  mem=%d MiB" % (2 * (i + 1), mp, mem_used_max()))
        if dropped is None and mp < IDLE_W:
            dropped = 2 * (i + 1)
    if dropped is not None and dropped <= 6:
        print("  VERDICT: decode ОСТАНОВЛЕН после обрыва (падение за %d с)" % dropped)
        verdicts.append("stopped@%ds" % dropped)
    elif dropped is not None:
        print("  VERDICT: decode ПРОДОЛЖАЛСЯ до конца (падение только на %d с)" % dropped)
        verdicts.append("continued@%ds" % dropped)
    else:
        print("  VERDICT: мощность не падала за %d с -- decode продолжался" % MONITOR_S)
        verdicts.append("continued>%ds" % MONITOR_S)
    time.sleep(3)
print("=== summary ===")
print("baseline mem MiB:", base_mem, " final mem MiB:", mem_used_max())
print("verdicts:", verdicts)
leak = mem_used_max() - base_mem
print("mem delta MiB (утечка KV если > ~200):", leak)
print("=== cancel test done ===")