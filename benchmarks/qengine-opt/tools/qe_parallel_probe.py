#!/usr/bin/env python3
"""qe_parallel_probe.py — зонд параллельных запросов QEngine (этап qe5).

Стартует СВОЙ сервер по start-команде движка из engines.json (config параметром;
по умолчанию qe0-base), ждёт готовности, шлёт N одновременных lc01-запросов
(131K, greedy, xhigh), затем по одному «разогретому» окну; считает агрегатный
throughput, E2E каждого запроса, энергию/температуру по опросу nvidia-smi.
Сравнение: N=1 (база) vs N=2 vs N=3. Ответы не скорит (детерминированы).
usage: python3 -I tools/qe_parallel_probe.py [--engine qe0-base] [--levels 1,2,3]
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = "/root/qeopt"


def smi(query):
    out = subprocess.run(
        ["nvidia-smi", "--query-gpu=" + query, "--format=csv,noheader,nounits"],
        capture_output=True, text=True).stdout.strip().splitlines()
    return out[0] if out else ""


class Poll(threading.Thread):
    def __init__(self, stop):
        super().__init__(daemon=True)
        self.stop = stop
        self.samples = []

    def run(self):
        while not self.stop.is_set():
            try:
                p, t, u = smi("power.draw,temperature.gpu,utilization.gpu").split(",")
                self.samples.append((float(p), float(t), float(u)))
            except Exception:
                pass
            time.sleep(2.0)
        # gpu_energy_j из суммарного счётчика недоступен дельтой без сумм —
        # оцениваем интегралом мощности по 2-сек окнам
        self.energy_j = sum(s[0] for s in self.samples) * 2.0
        self.max_temp = max([s[1] for s in self.samples], default=None)


def model_id(port):
    d = json.load(urllib.request.urlopen(
        "http://127.0.0.1:%d/v1/models" % port, timeout=5))
    return (d.get("data") or [{}])[0].get("id", "qwen4-35b-a3b-qengine")


NONCE = [0]


def post(port, content, timeout=900):
    # QEngine переиспользует общий KV-префикс: без уникального хвоста второй и
    # далее запросы того же текста считаются кэшированными. Нонсен в конце тела
    # ломает совпадение префикса -> полный префилл каждого замеряемого запроса.
    NONCE[0] += 1
    content = "Номер обращения: %d.\n" % NONCE[0] + content
    payload = {"model": model_id(port), "messages": [{"role": "user", "content": content}],
               "max_tokens": 1024, "temperature": 0, "top_p": 1,
               "reasoning_effort": "xhigh", "stream": False,
               "stream_options": {"include_usage": True}}
    req = urllib.request.Request(
        "http://127.0.0.1:%d/v1/chat/completions" % port,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.load(resp)
    return time.time() - t0, body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="qe0-base")
    ap.add_argument("--levels", default="1,2,3")
    args = ap.parse_args()
    eng = None
    for e in json.load(open(os.path.join(ROOT, "engines.json")))["engines"]:
        if e["id"] == args.engine:
            eng = e
    assert eng, "engine %s not found" % args.engine
    port = eng["port"]
    content = open(os.path.join(ROOT, "prompts", "lc01-multi-needle-r0.txt"),
                   encoding="utf-8").read()
    print("starting server for", args.engine, flush=True)
    srv = subprocess.Popen(["bash", "-c", eng["start"]],
                           stdout=open(os.path.join(ROOT, "probe-server.log"), "a"),
                           stderr=subprocess.STDOUT)
    try:
        t0 = time.time()
        while time.time() - t0 < 900:
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/v1/models" % port,
                                       timeout=3).read()
                break
            except Exception:
                time.sleep(5)
        else:
            raise SystemExit("server not ready")
        print("ready in %.0f s" % (time.time() - t0), flush=True)
        # прогрев одним запросом (прогрев KV/ядер вне замеров)
        dt, _ = post(port, content)
        print("warmup e2e=%.1f" % dt, flush=True)
        results = {}
        for n in [int(x) for x in args.levels.split(",")]:
            stop = threading.Event()
            poll = Poll(stop)
            poll.start()
            t0 = time.time()
            with cf.ThreadPoolExecutor(max_workers=n) as ex:
                futs = [ex.submit(post, port, content) for _ in range(n)]
                dts = [f.result()[0] for f in futs]
            wall = time.time() - t0
            stop.set()
            time.sleep(2.5)
            results[n] = {"per_req_s": [round(x, 1) for x in dts],
                          "wall_s": round(wall, 1),
                          "speedup_vs_serial_est": None,
                          "energy_j_window": round(poll.energy_j, 0),
                          "max_temp_c": poll.max_temp}
            print("N=%d wall=%.1fs per_req=%s E=%.0fJ Tmax=%s" % (
                n, wall, [round(x, 1) for x in dts], poll.energy_j,
                poll.max_temp), flush=True)
        base = results.get(1, {}).get("wall_s")
        for n, r in results.items():
            if base:
                r["throughput_ratio_vs_N1"] = round(
                    (n * base) / r["wall_s"], 2)
            r["j_per_req"] = round(r["energy_j_window"] / n, 0)
        out = os.path.join(ROOT, "probe-parallel.json")
        json.dump({"engine": args.engine, "results": results},
                  open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("WROTE", out)
    finally:
        srv.terminate()
        time.sleep(5)
        subprocess.run(["bash", "-c", "pkill -f 'server/app[.]py' || true"])


if __name__ == "__main__":
    main()
