#!/usr/bin/env python3
# freq_measure.py -- §3.2: фактические частоты SM/памяти, мощность, температура под нагрузкой.
# Шлёт запрос к РАБОТАЮЩЕМУ production-движку (порт 8085, без перезапуска) и параллельно
# снимает показатели nvidia-smi. Нагрузка: холодный prefill ~128K (вычислительный пик) + decode.
import json, time, subprocess, threading, urllib.request, os, sys
os.chdir("/root/q4lab")
sys.path.insert(0, "/root/q4lab")
import q4_bench as qb

BASE = "http://127.0.0.1:8085"
qb.MODEL_ID = json.load(urllib.request.urlopen(BASE + "/v1/models", timeout=10))["data"][0]["id"]

CTX = int(sys.argv[1]) if len(sys.argv) > 1 else 131072
GEN = int(sys.argv[2]) if len(sys.argv) > 2 else 512

samples = []          # [gpu_idx, sm_clk, mem_clk, power_W, temp_C, util]
stop = False

def sampler():
    while not stop:
        try:
            out = subprocess.check_output(
                ["nvidia-smi",
                 "--query-gpu=index,clocks.sm,clocks.mem,power.draw,temperature.gpu,utilization.gpu",
                 "--format=csv,noheader,nounits"], text=True)
            for ln in out.strip().split("\n"):
                p = [x.strip() for x in ln.split(",")]
                if len(p) >= 6:
                    try:
                        samples.append([int(p[0]), float(p[1]), float(p[2]),
                                        float(p[3]), float(p[4]), float(p[5])])
                    except ValueError:
                        pass
        except Exception:
            pass
        time.sleep(0.4)

# --- нагрузка ---
vk = "freq:%d" % int(time.time())
nrec = max(12, CTX // 73)
msgs = qb.messages(qb.build(vk, nrec, 0))
payload = {"model": qb.MODEL_ID, "messages": msgs, "max_tokens": GEN, "stream": True}
req = urllib.request.Request(BASE + "/v1/chat/completions",
                             data=json.dumps(payload).encode(),
                             headers={"Content-Type": "application/json"})

th = threading.Thread(target=sampler)
th.start()
t0 = time.time()
toks = 0
ttft = None
try:
    resp = urllib.request.urlopen(req, timeout=300)
    for raw in resp:
        line = raw.decode("utf-8", "ignore").strip()
        if not line.startswith("data:"):
            continue
        body = line[5:].strip()
        if body == "[DONE]":
            break
        try:
            ch = json.loads(body)
        except Exception:
            continue
        d = (ch.get("choices") or [{}])[0].get("delta", {}) or {}
        if d.get("content") or d.get("reasoning"):
            toks += 1
            if ttft is None:
                ttft = time.time() - t0
except Exception as e:
    print("load error: %r" % e)
stop = True
th.join()
dt = time.time() - t0

# --- агрегация по GPU ---
print("=== freq_measure: ctx=%d gen=%d tokens=%d ttft=%.2fs total=%.1fs ===" % (
    CTX, GEN, toks, ttft or -1, dt))
by_gpu = {}
for s in samples:
    by_gpu.setdefault(s[0], []).append(s)
if not by_gpu:
    print("NO_SAMPLES")
for g in sorted(by_gpu):
    rows = by_gpu[g]
    sm = [r[1] for r in rows]
    mem = [r[2] for r in rows]
    pw = [r[3] for r in rows]
    tp = [r[4] for r in rows]
    ut = [r[5] for r in rows]
    n = len(rows)
    print("GPU%d n=%d | SM clk max=%.0f avg=%.0f MHz | MEM clk max=%.0f avg=%.0f MHz | "
          "P max=%.0f avg=%.0f W | T max=%.1f avg=%.1f C | util max=%.0f avg=%.0f" % (
              g, n, max(sm), sum(sm) / n, max(mem), sum(mem) / n,
              max(pw), sum(pw) / n, max(tp), sum(tp) / n, max(ut), sum(ut) / n))
print("=== freq_measure done ===")