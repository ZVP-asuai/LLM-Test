#!/usr/bin/env python3
# ct130-ready.py — проверка готовности для ExecStartPost юнита strata-final в CT130. Код 0 только когда API отвечает
# (/health и /v1/models дают 200; ключ берётся из $STRATA_API_KEY, если он задан) И модель действительно занимает VRAM
# на каждой из заданных карт, и так устойчиво два замера подряд. Если основной процесс юнита уже умер — код 1 сразу.
# usage: ct130-ready.py --port 8080 --unit strata-final --gpus 0,1 --min-vram-mib 15000 --timeout 800
import argparse, subprocess, sys, time, urllib.error, urllib.request


def code(port, path, key):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path))
    if key:
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def vram():
    out = subprocess.run(["nvidia-smi", "--query-gpu=index,memory.used", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout
    return {int(a): int(b) for a, b in (x.split(",") for x in out.strip().splitlines() if "," in x)}


def state(port, gpus, need, key):
    v = vram()
    health, models = code(port, "/health", key), code(port, "/v1/models", key)
    used = [v.get(i, -1) for i in gpus]
    return {"health": health, "models": models, "vram": used,
            "ok": health == 200 and models == 200 and all(i in v and v[i] >= need for i in gpus)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--unit", required=True)
    ap.add_argument("--gpus", default="0,1")
    ap.add_argument("--min-vram-mib", type=int, default=15000)
    ap.add_argument("--timeout", type=int, default=600)
    a = ap.parse_args()
    gpus = [int(x) for x in a.gpus.split(",")]
    key = None
    try:
        import os
        key = os.environ.get("STRATA_API_KEY") or None
    except Exception:
        key = None
    end, n, last = time.time() + a.timeout, 0, None
    while time.time() < end:
        s = state(a.port, gpus, a.min_vram_mib, key)
        n += 1
        if s["ok"]:
            time.sleep(3)
            s2 = state(a.port, gpus, a.min_vram_mib, key)  # устойчиво, а не мгновенный выброс
            if s2["ok"]:
                print("READY after %d checks: health=%s models=%s vram=%s >= %d MiB on GPUs %s" % (
                    n, s2["health"], s2["models"], s2["vram"], a.min_vram_mib, gpus), flush=True)
                return 0
        st = subprocess.run(["systemctl", "is-active", a.unit], capture_output=True, text=True).stdout.strip()
        if st in ("failed", "inactive"):
            print("NOT READY: unit %s (checks=%d, last=%s)" % (st, n, last), flush=True)
            return 1
        last = s
        if n % 10 == 1:
            print("waiting %ds: health=%s models=%s vram=%s" % (int(time.time() - (end - a.timeout)), s["health"], s["models"], s["vram"]), flush=True)
        time.sleep(3)
    print("NOT READY after timeout: %s" % last, flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
