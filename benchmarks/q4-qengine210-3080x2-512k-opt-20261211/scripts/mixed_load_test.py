#!/usr/bin/env python3
# mixed_load_test.py -- совместное выполнение prefill и decode (v2).
# A: длинная генерация (промпт, вынуждающий много токенов). B: холодный длинный prefill.
# B приходит через 1.5 с после первого токена A. Меряем простои A между токенами
# во время prefill B, TTFT B. Профиль движка задаётся снаружи.
import json, time, threading, urllib.request, sys, os
os.chdir("/root/q4lab")
sys.path.insert(0, "/root/q4lab")
import q4_bench as qb

BASE = "http://127.0.0.1:8085"
qb.MODEL_ID = json.load(urllib.request.urlopen(BASE + "/v1/models", timeout=10))["data"][0]["id"]

LONG_A = ("Напиши максимально подробный и длинный структурированный отчёт о том, как устроены и "
          "оптимизируются современные большие языковые модели: архитектура, внимание, KV-кэш, квантование, "
          "спекулятивное декодирование, планировщик. Разбей на много разделов, приводи примеры и подробные "
          "объяснения каждого аспекта. Пиши очень длинно и подробно, не давай кратких выводов, раскрывай "
          "тему полностью до самого конца.")

def build_A():
    # уникальность через идентификатор сессии -- чтобы A не попадал в префикс-кэш при повторных прогонах
    sess = str(time.time()).replace(".", "")
    return [{"role": "user", "content": "Идентификатор сессии: " + sess + ". " + LONG_A}]

def build_B(ctx):
    vk = "%d:B-%s" % (ctx, str(time.time()).replace(".", ""))
    nrec = max(12, ctx // 73)
    return qb.messages(qb.build(vk, nrec, 0))

def stream_req(messages, max_tokens, tag, ts_list, first_evt):
    payload = {"model": qb.MODEL_ID, "messages": messages, "max_tokens": max_tokens, "stream": True}
    req = urllib.request.Request(BASE + "/v1/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=600)
        for raw in resp:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                break
            try:
                chunk = json.loads(body)
            except Exception:
                continue
            ch = (chunk.get("choices") or [{}])[0]
            delta = ch.get("delta", {}) or {}
            if delta.get("content") or delta.get("reasoning"):
                ts_list.append(time.time())
                if first_evt is not None and not first_evt.is_set():
                    first_evt.set()
    except Exception as e:
        print("  [%s] stream error: %r" % (tag, e))

def pct(s, q):
    return s[min(len(s) - 1, int(len(s) * q))] if s else 0.0

ctx_B = int(sys.argv[1]) if len(sys.argv) > 1 else 131072
gen_A = int(sys.argv[2]) if len(sys.argv) > 2 else 8192
label = sys.argv[3] if len(sys.argv) > 3 else "default"

print("=== mixed load [%s] start %s ===" % (label, time.strftime("%H:%M:%S")))
print("A: длинная генерация gen<=%d | B: ctx~%d (cold prefill)" % (gen_A, ctx_B))
msgsA = build_A()
msgsB = build_B(ctx_B)

tsA, tsB = [], []
firstA = threading.Event()
tA0 = time.time()
thA = threading.Thread(target=stream_req, args=(msgsA, gen_A, "A", tsA, firstA))
thA.start()
firstA.wait(timeout=180)
time.sleep(1.5)
tB_send = time.time()
stream_req(msgsB, 256, "B", tsB, None)
tB_end = time.time()
thA.join(timeout=600)

ttft_A = (tsA[0] - tA0) if tsA else None
ttft_B = (tsB[0] - tB_send) if tsB else None
b_pre_end = tsB[0] if tsB else tB_end
gaps_during_B = sorted(tsA[i] - tsA[i - 1] for i in range(1, len(tsA))
                       if tB_send <= tsA[i - 1] <= b_pre_end)
all_gaps_A = sorted(tsA[i] - tsA[i - 1] for i in range(1, len(tsA)))
a_decode_span = (tsA[-1] - tsA[0]) if len(tsA) > 1 else 0.0

print("A: %d tokens, TTFT=%s s, decode span=%.1fs" % (
    len(tsA), "%.1f" % ttft_A if ttft_A else "n/a", a_decode_span))
print("B: TTFT=%s s, total=%.1fs, %d tokens" % (
    "%.1f" % ttft_B if ttft_B else "n/a", tB_end - tB_send, len(tsB)))
if gaps_during_B:
    print("A gaps during B prefill: n=%d max=%.3fs p95=%.3fs mean=%.3fs" % (
        len(gaps_during_B), gaps_during_B[-1], pct(gaps_during_B, 0.95),
        sum(gaps_during_B) / len(gaps_during_B)))
else:
    print("A gaps during B prefill: НЕТ перекрытия (A не декодировал во время prefill B)")
if all_gaps_A:
    print("A gaps overall: max=%.3fs p95=%.3fs median=%.3fs" % (
        all_gaps_A[-1], pct(all_gaps_A, 0.95), pct(all_gaps_A, 0.5)))
print("=== mixed load [%s] done ===" % label)