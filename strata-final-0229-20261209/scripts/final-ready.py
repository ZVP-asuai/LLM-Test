#!/usr/bin/env python3
# final-ready.py — проверка готовности для ExecStartPost юнита (CT128). Код 0 только когда API отвечает (/health и /v1/models
# дают 200) И модель действительно занимает VRAM на каждой из заданных карт, и так устойчиво два замера подряд.
# Если основной процесс юнита уже умер — код 1 сразу.
# usage: final-ready.py --port 8080 --unit strata-final --gpus 0,1 --min-vram-mib 15000 --timeout 600
import argparse, importlib.util, time

F = "/var/lib/strata-data/final-20261209"
spec = importlib.util.spec_from_file_location("lib", F + "/bin/final-lib.py")
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)


def state(port, gpus, need):
    g = {x["index"]: x for x in lib.gpus()}
    return {"health": lib.http_code(port, "/health"), "models": lib.http_code(port, "/v1/models"),
            "vram": [g[i]["used_mib"] if i in g else -1 for i in gpus],
            "ok": lib.http_code(port, "/health") == 200 and lib.http_code(port, "/v1/models") == 200
                  and all(i in g and g[i]["used_mib"] >= need for i in gpus)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--unit", required=True)
    ap.add_argument("--gpus", default="0,1")
    ap.add_argument("--min-vram-mib", type=int, default=15000)
    ap.add_argument("--timeout", type=int, default=600)
    a = ap.parse_args()
    gpus = [int(x) for x in a.gpus.split(",")]
    end, n, last = time.time() + a.timeout, 0, None
    while time.time() < end:
        s = state(a.port, gpus, a.min_vram_mib)
        n += 1
        if s["ok"]:
            time.sleep(3)
            s2 = state(a.port, gpus, a.min_vram_mib)  # устойчиво, а не мгновенный выброс
            if s2["ok"]:
                print("READY after %d checks: health=%s models=%s vram=%s >= %d MiB on GPUs %s" % (
                    n, s2["health"], s2["models"], s2["vram"], a.min_vram_mib, gpus), flush=True)
                return 0
        st = lib.sh("systemctl is-active " + a.unit).stdout.strip()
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
    raise SystemExit(main())
