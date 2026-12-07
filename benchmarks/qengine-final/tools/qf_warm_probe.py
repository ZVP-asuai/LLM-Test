#!/usr/bin/env python3
"""qf_warm_probe.py — многошаговый диалог и переиспользование KV на Wmax.

Один сервер, 4 реплики одним диалогом:
 T1 полный корпус lc01 (точный вопрос JSON) — холодный (cached=0);
 T2..T4 короткие уточняющие вопросы по тому же контексту (история сообщений
    растёт) — должны обслуживаться из KV-префикса (cached_tokens растёт);
 ответы ассистента добавляются в messages (многошаговый диалог).
Фиксируются: ttft/total/prefill/decode/usage/cached_tokens по каждой реплике
и суммарная энергия диалога. Результат: probe-warm.json.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import signal
import subprocess
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lcr2", os.path.join(HERE, "lc-runner.py"))
lcr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lcr)


class Pow(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.samples = []
        self.stop_flag = threading.Event()

    def run(self):
        while not self.stop_flag.is_set():
            try:
                o = subprocess.check_output(
                    ["nvidia-smi", "--query-gpu=power.draw,temperature.gpu",
                     "--format=csv,noheader,nounits"], text=True, timeout=5)
                pw, tc = [float(x) for x in o.strip().split(",")]
                self.samples.append((time.time(), pw, tc))
            except Exception:
                pass
            self.stop_flag.wait(2)


def chat_stream(base, messages, max_tokens, effort="xhigh"):
    p = {"model": messages and MODEL[0], "stream": True, "temperature": 0.0,
         "top_p": 1.0, "max_tokens": max_tokens,
         "reasoning_effort": effort, "messages": messages,
         "stream_options": {"include_usage": True}}
    t0 = time.monotonic()
    req = urllib.request.Request(base + "/chat/completions",
                                 data=json.dumps(p).encode(),
                                 headers={"Content-Type": "application/json"})
    ttft = None
    content, reasoning, usage, finish = [], [], None, None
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
            piece = d.get("content") or ""
            rz = d.get("reasoning") or d.get("reasoning_content") or ""
            if (piece or rz) and ttft is None:
                ttft = time.monotonic() - t0
            if piece:
                content.append(piece)
            if rz:
                reasoning.append(rz)
    total = time.monotonic() - t0
    return {"ttft_s": round(ttft, 3) if ttft else None,
            "total_s": round(total, 3),
            "usage": usage, "finish": finish,
            "content": "".join(content),
            "reasoning_chars": len("".join(reasoning))}


ap = argparse.ArgumentParser()
ap.add_argument("--engine", default="qf-final")
ap.add_argument("--engines", default="/root/qefinal/engines.json")
ap.add_argument("--prompt", default="/root/qefinal/prompts-512K/lc01-multi-needle-r0.txt")
ap.add_argument("--out", default="/root/qefinal/probe-warm.json")
ap.add_argument("--port", default="8085")
a = ap.parse_args()
cfg = {e["id"]: e for e in json.load(open(a.engines))["engines"]}[a.engine]
base = "http://127.0.0.1:%s/v1" % cfg["port"]
MODEL = ["qwen4-35b-a3b-qengine"]

logf = open("/root/qefinal/logs-warm-server.log", "w")
proc = subprocess.Popen(["bash", "-c", cfg["start"]], stdout=logf,
                        stderr=subprocess.STDOUT, preexec_fn=os.setsid)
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
    follow = ["Теперь без объяснений: какое сопротивление было после ремонта? Одно число.",
              "Какую ревизию схемы считать действующей? Только номер ревизии.",
              "Какое напряжение было на KM-204:A1 до ремонта и после — одной строкой?"]
    pow_ = Pow()
    pow_.start()
    t_all0 = time.time()

    # v2 (ТЗ §9): холодный запрос -> повтор того же запроса (тот же контекст)
    # -> продолжение диалога (3 уточнения, всего ≥4 сообщения) -> повторное
    # использование длинного документа в НОВОМ диалоге (префикс-кэш).
    def do(kind, m, mt):
        r = chat_stream(base, m, mt)
        r["kind"] = kind
        return r

    m_doc = [{"role": "user", "content": corpus}]
    steps = [do("cold", m_doc, 1024)]                    # T1 холодный
    steps.append(do("repeat-same-request", m_doc, 1024))  # T2 повтор контекста
    msgs = m_doc + [{"role": "assistant", "content": steps[1]["content"]}]
    for q in follow:                                      # T3..T5 диалог
        msgs.append({"role": "user", "content": q})
        r = do("dialog-continuation", msgs, 256)
        msgs.append({"role": "assistant", "content": r["content"]})
        steps.append(r)
    steps.append(do("doc-reuse-new-conversation",            # T6 документ снова
                    [{"role": "user", "content": corpus}], 1024))
    turns = []
    for i, r in enumerate(steps, 1):
        turns.append({"turn": i, "kind": r["kind"],
                      "sha256_user": hashlib.sha256(corpus.encode()).hexdigest()[:12],
                      "ttft_s": r["ttft_s"], "total_s": r["total_s"],
                      "pt": (r.get("usage") or {}).get("prompt_tokens"),
                      "cached": ((r.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens"),
                      "finish": r["finish"], "reasoning_chars": r["reasoning_chars"],
                      "content_head": r["content"][:200]})
    pow_.stop_flag.set()
    total_wall = round(time.time() - t_all0, 1)
    pw = [s[1] for s in pow_.samples] or [0]
    out = {"engine": a.engine, "prompt": os.path.basename(a.prompt),
           "turns": turns, "wall_s": total_wall,
           "avg_power_w": round(sum(pw) / len(pw), 1),
           "max_temp_c": max(s[2] for s in pow_.samples) if pow_.samples else None}
    # KV-reuse-диагноз: cached растёт от реплики к реплике
    caches = [t["cached"] or 0 for t in turns]
    out["kv_reuse_seen"] = len(caches) >= 2 and caches[-1] >= max(caches[0], 1)
    json.dump(out, open(a.out, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False)[:800])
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
