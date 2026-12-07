#!/usr/bin/env python3
"""qf_par_probe.py — многопоточная производительность (ТЗ §8.2).

Один сервер: из start-строки движка FLASH_MAX_SEQS и --max-ctx патчатся на
conc и 16K (короткий контекст 8K-запроса). Конкордантно шлются ОДИНАКОВЫЕ
запросы (общий префикс KV); измеряются индивидуальный TTFT/decode каждого и
СУММАРНЫЙ throughput системы (не смешивать!). Фиксируется фактическое число
последовательностей из env-строки server.log. Результат: par-<engine>-<conc>.json.
"""
import argparse
import importlib.util
import json
import os
import re
import signal
import subprocess
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lcrp", os.path.join(HERE, "lc-runner.py"))
lcr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lcr)


def chat_stream(base, model, content, max_tokens, effort="xhigh"):
    p = {"model": model, "stream": True, "temperature": 0.0, "top_p": 1.0,
         "max_tokens": max_tokens, "reasoning_effort": effort,
         "messages": [{"role": "user", "content": content}],
         "stream_options": {"include_usage": True}}
    t0 = time.monotonic()
    req = urllib.request.Request(base + "/chat/completions",
                                 data=json.dumps(p).encode(),
                                 headers={"Content-Type": "application/json"})
    ttft, content_parts, usage, finish = None, [], None, None
    with urllib.request.urlopen(req, timeout=3600) as resp:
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
                content_parts.append(d["content"])
    total = time.monotonic() - t0
    return {"ttft_s": round(ttft, 3) if ttft else None, "total_s": round(total, 3),
            "usage": usage, "finish": finish}


ap = argparse.ArgumentParser()
ap.add_argument("--engine", required=True)
ap.add_argument("--engines", default="/root/qefinal/engines.json")
ap.add_argument("--prompt", default="/root/qefinal/prompts-8K/lc01-multi-needle-r0.txt")
ap.add_argument("--conc", type=int, default=1)
ap.add_argument("--max-tokens", type=int, default=256)
ap.add_argument("--out", default="")
a = ap.parse_args()
cfg = {e["id"]: e for e in json.load(open(a.engines))["engines"]}[a.engine]
start = re.sub(r"FLASH_MAX_SEQS=\S+", "FLASH_MAX_SEQS=%d" % a.conc, cfg["start"])
start = re.sub(r"--max-ctx \S+", "--max-ctx 16K", start)
base = "http://127.0.0.1:%s/v1" % cfg["port"]
out_path = a.out or "par-%s-%d.json" % (a.engine, a.conc)

logp = "/root/qefinal/logs-par-server-%s-%d.log" % (a.engine, a.conc)
logf = open(logp, "w")
proc = subprocess.Popen(["bash", "-c", start], stdout=logf,
                        stderr=subprocess.STDOUT, preexec_fn=os.setsid)
MODEL = ["qwen4-35b-a3b-qengine"]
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
    # прогрев: один короткий запрос (стабилизация частот/кэшей)
    w = chat_stream(base, MODEL[0], corpus, 16)
    results = []
    lock = threading.Lock()

    def one(i):
        r = chat_stream(base, MODEL[0], corpus, a.max_tokens)
        with lock:
            results.append((i, r))

    ths = [threading.Thread(target=one, args=(i,)) for i in range(a.conc)]
    t0 = time.monotonic()
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    wall = time.monotonic() - t0
    reqs = []
    for i, r in sorted(results):
        u = r.get("usage") or {}
        ct = u.get("completion_tokens") or 0
        dec = (round(ct / (r["total_s"] - r["ttft_s"]), 1)
               if ct and r["ttft_s"] and r["total_s"] > r["ttft_s"] else None)
        reqs.append({"i": i, "ttft_s": r["ttft_s"], "total_s": r["total_s"],
                     "completion_tokens": ct, "decode_tps": dec,
                     "finish": r["finish"],
                     "cached": ((u.get("prompt_tokens_details") or {}).get("cached_tokens"))})
    tot_ct = sum(r["completion_tokens"] for r in reqs)
    decs = sorted(r["decode_tps"] for r in reqs if r["decode_tps"])
    envline = ""
    seq_line = ""
    for ln in open(logp, encoding="utf-8", errors="replace"):
        low = ln.lower()
        if low.startswith("env:"):
            envline = ln.strip()[:200]
        if "per conversation" in low:
            seq_line = ln.strip()[:200]
    out = {"engine": a.engine, "conc": a.conc, "max_ctx": "16K",
           "start_cmd": start, "env_line": envline, "served_line": seq_line,
           "warm_ttft_s": w["ttft_s"], "requests": reqs,
           "wall_s": round(wall, 1), "total_completion_tokens": tot_ct,
           "agg_decode_tps": round(tot_ct / wall, 1) if wall > 0 else None,
           "median_req_decode_tps": (decs[len(decs) // 2] if decs else None),
           "min_req_decode_tps": decs[0] if decs else None,
           "all_finished": all(r["finish"] in ("stop", "length") for r in reqs)}
    json.dump(out, open(out_path, "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("engine", "conc", "agg_decode_tps",
                                          "median_req_decode_tps", "min_req_decode_tps",
                                          "all_finished")}))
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
