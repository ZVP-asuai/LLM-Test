#!/usr/bin/env python3
"""ct131-soak.py — Э10: 8-часовой тест стабильности против БОЕВОГО systemd-сервера
qengine-qwen4-akf (порт 8085). Реалистичная нагрузка: последовательные запросы с
документами окон 32K/64K/128K (ротация), периодически 256K (каждые 8 раундов) и
384K (каждые 16); в каждом раунде параллельно шёл короткий probe-запрос — проверка
очередей при FLASH_MAX_SEQS=1. Контроль: TTFT/decode (деградация первой/второй
половин), VRAM, RAM, t°GPU (стоп при 3x>70C подряд), живость процесса, одиночность
экземпляра, CUDA/OOM в API и логе движка. Артефакты: soak/requests.jsonl,
soak/telemetry.jsonl, soak/errors.jsonl, soak/summary.json, ct131-soak.flag."""
import glob
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request

ROOT = "/root/ct131-test"
OUT = os.path.join(ROOT, "soak")
BASE = "http://127.0.0.1:8085/v1"
MODEL = "qwen4-35b-a3b-qengine"
DUR_S = int(os.environ.get("SOAK_HOURS", "8")) * 3600
QUESTION = ("Кратко резюмируй приложенный документ ровно 3 предложениями "
            "на русском, без Markdown.")
K_OF = {32768: "32K", 65536: "64K", 131072: "128K", 262144: "256K", 393216: "384K"}
WINDOWS = [32768, 65536, 131072]
TELL_LOG = os.path.expanduser("~/.cache/qengine/logs/qwen4-35b-a3b-qengine.log")

os.makedirs(OUT, exist_ok=True)
stop = {"reason": None}
lock = threading.Lock()


def log(fname, obj):
    with lock, open(os.path.join(OUT, fname), "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def gpu_sample():
    try:
        o = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,"
             "temperature.gpu,power.draw", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15).stdout.strip()
        u, m, t, p = [float(x) for x in o.split(",")]
        return {"util": u, "mem_mib": m, "temp_c": t, "power_w": p}
    except Exception as e:
        return {"err": str(e)[:120]}


def ram_avail_gb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable"):
                    return round(int(line.split()[1]) / 1048576.0, 1)
    except Exception:
        pass
    return None


def telemetry_loop():
    hot = 0
    while not stop["reason"]:
        s = gpu_sample()
        s["ram_avail_gb"] = ram_avail_gb()
        s["ts"] = round(time.time(), 1)
        log("telemetry.jsonl", s)
        t = s.get("temp_c")
        if t is not None:
            hot = hot + 1 if t > 70 else 0
            if hot >= 3:
                stop["reason"] = "overheat_3x70"
        time.sleep(30)


def chat(doc_text, stream=True, max_tokens=256, timeout=3600, effort=None):
    payload = {"model": MODEL, "max_tokens": max_tokens, "stream": stream,
               "messages": [{"role": "user",
                             "content": (doc_text or "") + "\n\n" + QUESTION}]}
    if effort:
        payload["reasoning_effort"] = effort
    req = urllib.request.Request(
        BASE + "/chat/completions", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if not stream:
            j = json.load(r)
            return {"total_s": round(time.monotonic() - t0, 2),
                    "finish": j["choices"][0].get("finish_reason"),
                    "usage": j.get("usage")}
        ttft = None
        finish = None
        chars = 0
        usage = None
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
            if c.get("usage"):
                usage = c["usage"]
            d = (c.get("choices") or [{}])[0]
            if d.get("finish_reason"):
                finish = d["finish_reason"]
            delta = d.get("delta") or {}
            piece = delta.get("content") or ""
            if piece:
                if ttft is None:
                    ttft = round(time.monotonic() - t0, 3)
                chars += len(piece)
        total = round(time.monotonic() - t0, 2)
        tok = (usage or {}).get("completion_tokens") or max(1, chars // 4)
        dec = total - (ttft or total)
        return {"ttft_s": ttft, "total_s": total, "finish": finish,
                "completion_tokens": tok,
                "decode_tps": round(tok / dec, 1) if dec > 0.5 else None,
                "usage": usage}


def probe():
    """Короткий запрос, стартует через 1.5с после основного — проверка очереди."""
    time.sleep(1.5)
    try:
        return chat(None, stream=False, max_tokens=8, timeout=1200, effort="off")
    except Exception as e:
        return {"err": str(e)[:200]}


def engine_procs():
    o = subprocess.run(["pgrep", "-f", "server/app[.]py"],
                       capture_output=True, text=True).stdout.split()
    return len(o)


def scan_engine_log(mark):
    """Возвращает (новый mark, найденные фатальные строки с начала проверки)."""
    try:
        size = os.path.getsize(TELL_LOG)
    except OSError:
        return mark, []
    if mark is None:
        return size, []
    hits = []
    if size > mark:
        with open(TELL_LOG, "rb") as f:
            f.seek(mark)
            chunk = f.read(size - mark).decode("utf-8", "replace")
        for line in chunk.splitlines():
            if any(k in line for k in ("CUDA error", "out of memory",
                                       "OOM", "aborted")):
                hits.append(line[:200])
    return size, hits


def main():
    t_start = time.time()
    docs = {w: {} for w in K_OF}
    for w, k in K_OF.items():
        for p in sorted(glob.glob(os.path.join(ROOT, "prompts-" + k, "*.md")))[:2]:
            with open(p, encoding="utf-8", errors="replace") as f:
                docs[w][os.path.basename(p)] = f.read()
    reqs = {w: [] for w in K_OF}
    fails = []
    probes = []
    rnd = 0
    logmark = None
    threading.Thread(target=telemetry_loop, daemon=True).start()
    while time.time() - t_start < DUR_S and not stop["reason"]:
        if rnd % 16 == 15:
            w = 393216
        elif rnd % 8 == 7:
            w = 262144
        else:
            w = WINDOWS[rnd % 3]
        procs = engine_procs()
        if procs != 1:
            stop["reason"] = "instance_count=%d" % procs
            break
        th = threading.Thread(target=lambda: probes.append(probe()))
        th.start()
        try:
            name, text = next(iter(docs[w].items()))
            res = chat(text)
            res.update({"ts": round(time.time(), 1), "window": w, "doc": name,
                        "round": rnd})
            reqs[w].append(res)
            log("requests.jsonl", res)
            if res.get("finish") not in ("stop", "length"):
                fails.append({"round": rnd, "why": "finish=%s" % res.get("finish")})
        except (urllib.error.URLError, urllib.error.HTTPError, OSError,
                Exception) as e:  # noqa: BLE001 — фиксировать любой сбой API
            msg = str(e)[:300]
            fails.append({"round": rnd, "window": w, "err": msg})
            log("errors.jsonl", {"ts": round(time.time(), 1), "round": rnd,
                                 "window": w, "err": msg})
            if "out of memory" in msg.lower() or "OOM" in msg:
                stop["reason"] = "oom_api"
            elif "CUDA" in msg:
                n10 = sum(1 for f in fails if "CUDA" in str(f.get("err", ""))
                          and f.get("round", 0) > rnd - 10)
                if n10 >= 5:
                    stop["reason"] = "cuda_repeats"
        th.join(timeout=1300)
        logmark, hits = scan_engine_log(logmark)
        for h in hits:
            log("errors.jsonl", {"ts": round(time.time(), 1), "round": rnd,
                                 "logline": h})
        if any("out of memory" in h.lower() or "CUDA error" in h for h in hits):
            stop["reason"] = stop["reason"] or "engine_log_fatal"
        rnd += 1
    # -------- итог --------
    ok = [r for v in reqs.values() for r in v]
    half = len(ok) // 2
    ok_sorted = sorted(ok, key=lambda r: r["ts"])
    dec1 = [r["decode_tps"] for r in ok_sorted[:half] if r.get("decode_tps")]
    dec2 = [r["decode_tps"] for r in ok_sorted[half:] if r.get("decode_tps")]
    tele = []
    try:
        with open(os.path.join(OUT, "telemetry.jsonl"), encoding="utf-8") as f:
            tele = [json.loads(x) for x in f if x.strip()]
    except OSError:
        pass
    temps = [t["temp_c"] for t in tele if t.get("temp_c") is not None]
    mems = [t["mem_mib"] for t in tele if t.get("mem_mib") is not None]
    summary = {
        "duration_s": round(time.time() - t_start),
        "rounds": rnd, "requests_ok": len(ok), "fails": len(fails),
        "stop_reason": stop["reason"],
        "by_window": {K_OF[w]: {
            "n": len(v),
            "ttft_avg": round(sum(r["ttft_s"] for r in v) / len(v), 2) if v else None,
            "total_avg": round(sum(r["total_s"] for r in v) / len(v), 1) if v else None,
            "decode_tps_avg": round(sum(r["decode_tps"] for r in v
                                        if r.get("decode_tps"))
                                    / max(1, sum(1 for r in v
                                                 if r.get("decode_tps"))), 1)
        } for w, v in reqs.items() if v},
        "decode_first_half_avg": round(sum(dec1) / len(dec1), 1) if dec1 else None,
        "decode_second_half_avg": round(sum(dec2) / len(dec2), 1) if dec2 else None,
        "max_gpu_temp_c": max(temps) if temps else None,
        "max_vram_mib": max(mems) if mems else None,
        "ram_avail_min_gb": min([t["ram_avail_gb"] for t in tele
                                 if t.get("ram_avail_gb") is not None] or [None]),
        "probe_avg_s": round(sum(p.get("total_s", 0) for p in probes
                                 if isinstance(p, dict))
                             / max(1, len([p for p in probes
                                           if isinstance(p, dict)
                                           and "total_s" in p])), 1),
        "fails_detail": fails[-20:],
    }
    with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    with open(os.path.join(ROOT, "ct131-soak.flag"), "w", encoding="utf-8") as f:
        f.write("SOAK_DONE %s reason=%s ok=%s fails=%s rounds=%s\n" % (
            time.strftime("%F %H:%M"), stop["reason"] or "duration",
            summary["requests_ok"], summary["fails"], rnd))
    print("SOAK summary:", json.dumps(summary, ensure_ascii=False)[:500])


if __name__ == "__main__":
    main()
