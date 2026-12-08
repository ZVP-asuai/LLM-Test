#!/usr/bin/env python3
"""ct131-load60.py — Э10 (редизайн ТЗ от 2026-12-07): ускоренный контрольный
тест стабильности, ровно 60 минут, против БОЕВОГО systemd-сервера
qengine-qwen4-akf (порт 8085). Фазы по wall-clock:
  0-5   подготовка: версия (API+лог), API, GPU, базовые VRAM/RAM/t°/W, контроль 32K
  5-20  обычная нагрузка: циклы 32K/64K/128K + probe (+1.5 c) — очередь MAX_SEQS=1
  20-40 тяжёлая: 1x256K, 2x384K подряд; фактические токены; VRAM после каждого;
        отсутствие деградации decode относительно фазы 5-20 (порог 10%)
  40-50 стабильность: цикл 128K; повторное использование API; рост VRAM/RAM;
        отсутствие CUDA-ошибок
  50-60 заключительная: API-контроль 32K RU+xhigh (+ Z-Code-сессия оператором),
        финальная телеметрия, отчёт
Телеметрия каждые 15 c: t°core, t°memory(junction, может быть N/A), VRAM, RAM,
util, power, CPU%, живость API (мс), состояние юнита, CUDA/OOM в логе движка.
Стоп немедленно: t°>=70, OOM, >=3 CUDA за 5 мин, потеря API (2x подряд),
VRAM > старт+2000 MiB, зависание (запрос дольше своего timeout).
Артефакты: load60/{requests,telemetry,errors}.jsonl, load60/summary.json,
load60/diag-*.txt, ct131-load60.flag. 8 критериев успеха — в summary.checks."""
import glob
import json
import os
import subprocess
import threading
import time
import urllib.request

ROOT = "/root/ct131-test"
OUT = os.path.join(ROOT, "load60")
BASE = "http://127.0.0.1:8085/v1"
MODEL = "qwen4-35b-a3b-qengine"
DUR = 3600.0
TELE_PERIOD = 15.0
Q32 = "Кратко резюмируй приложенный документ ровно 3 предложениями на русском, без Markdown."
ELOG = os.path.expanduser("~/.cache/qengine/logs/qwen4-35b-a3b-qengine.log")
TELE_FIELDS = ("timestamp,power.draw,temperature.gpu,temperature.memory,"
               "utilization.gpu,memory.used,clocks.sm")

os.makedirs(OUT, exist_ok=True)
T0 = time.time()
lock = threading.Lock()
stop = {"reason": None}
BASELINE = {}


def now_s():
    return round(time.time() - T0, 1)


def jline(fname, obj):
    with lock, open(os.path.join(OUT, fname), "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def gpu():
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=" + TELE_FIELDS,
                            "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=15).stdout.strip()
        p, w, c, mc, u, v, sm = [x.strip() for x in o.split(",")]
        num = lambda s: None if s.upper() in ("N/A", "[N/A]", "") else float(s)
        return {"power_w": num(w), "core_c": num(c), "mem_c": num(mc),
                "util": num(u), "mem_mib": num(v), "sm_mhz": num(sm)}
    except Exception as e:
        return {"err": str(e)[:150]}


CPU_PREV = [None]


def cpu_pct():
    try:
        with open("/proc/stat") as f:
            parts = f.readline().split()[1:8]
        vals = [int(x) for x in parts]
        tot = sum(vals)
        prev = CPU_PREV[0]
        CPU_PREV[0] = (tot, vals[3] + vals[4])
        if prev and tot > prev[0]:
            idle = (vals[3] + vals[4]) - prev[1]
            return round(100.0 * (1.0 - idle / (tot - prev[0])), 1)
    except Exception:
        pass
    return None


def ram_avail():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable"):
                    return round(int(line.split()[1]) / 1048576.0, 2)
    except Exception:
        pass
    return None


def unit_active():
    return subprocess.run(["systemctl", "is-active", "qengine-qwen4-akf"],
                          capture_output=True, text=True).stdout.strip()


def api_alive():
    t = time.monotonic()
    try:
        with urllib.request.urlopen(BASE + "/models", timeout=10) as r:
            ok = r.status == 200
        return {"api_ms": round((time.monotonic() - t) * 1000), "api": ok}
    except Exception as e:
        return {"api_ms": round((time.monotonic() - t) * 1000), "api": False,
                "api_err": str(e)[:100]}


LOG_MARK = [None]


def scan_log():
    try:
        size = os.path.getsize(ELOG)
    except OSError:
        return LOG_MARK[0], []
    if LOG_MARK[0] is None or size < LOG_MARK[0]:
        LOG_MARK[0] = size
        return LOG_MARK[0], []
    hits = []
    if size > LOG_MARK[0]:
        with open(ELOG, "rb") as f:
            f.seek(LOG_MARK[0])
            for line in f.read(size - LOG_MARK[0]).decode("utf-8", "replace").splitlines():
                # только фатальные маркеры; отладочные строки [qflash] (содержат
                # "OOM" как часть лексики кэш-статистики) игнорируем
                if "[qflash]" in line:
                    continue
                if any(k in line for k in ("CUDA error", "out of memory",
                                           "illegal memory", "Traceback")):
                    hits.append(line[:180])
    LOG_MARK[0] = size
    return LOG_MARK[0], hits


def telemetry_loop():
    miss = 0
    while not stop["reason"] and time.time() - T0 < DUR:
        g = gpu()
        a = api_alive()
        s = {"t_s": now_s(), "cpu_pct": cpu_pct(),
             "ram_gb": ram_avail(), "unit": unit_active()}
        s.update(g)
        s.update(a)
        _, hits = scan_log()
        if hits:
            for h in hits:
                jline("errors.jsonl", {"t_s": now_s(), "logline": h})
        # ---- стоп-условия мониторинга ----
        if g.get("core_c") is not None and g["core_c"] >= 70.0:
            stop["reason"] = "gpu_temp>=70 (%.1fC)" % g["core_c"]
        if a["api"] is False:
            miss += 1
            if miss >= 2:
                stop["reason"] = stop["reason"] or "api_lost_2x"
        else:
            miss = 0
        if s.get("mem_mib") and BASELINE.get("mem_mib") and \
                s["mem_mib"] > BASELINE["mem_mib"] + 2000:
            stop["reason"] = stop["reason"] or "vram_growth>2000MiB"
        cuda_hits = [e for e in read_errs() if "CUDA" in str(e) and
                     e["t_s"] > now_s() - 300]
        if len(cuda_hits) >= 3:
            stop["reason"] = stop["reason"] or "cuda_x3_5min"
        jline("telemetry.jsonl", s)
        time.sleep(TELE_PERIOD)


def read_errs():
    p = os.path.join(OUT, "errors.jsonl")
    try:
        with open(p, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except OSError:
        return []


def load_docs():
    docs = {}
    for k in ("32K", "64K", "128K", "256K", "384K"):
        fs = sorted(glob.glob(os.path.join(ROOT, "prompts-" + k, "*.t*")))
        d = []
        for p in fs[:3]:
            with open(p, encoding="utf-8", errors="replace") as f:
                d.append((os.path.basename(p), f.read()))
        docs[k] = d
    return docs


def chat(doc, max_tokens=256, effort="xhigh", timeout=1200, stream=True):
    payload = {"model": MODEL, "max_tokens": max_tokens, "stream": stream,
               "reasoning_effort": effort,
               "messages": [{"role": "user",
                             "content": ((doc + "\n\n") if doc else "") + Q32}]}
    req = urllib.request.Request(
        BASE + "/chat/completions", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    t = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if not stream:
            j = json.load(r)
            return {"total_s": round(time.monotonic() - t, 2),
                    "finish": j["choices"][0].get("finish_reason"),
                    "usage": j.get("usage"), "content": (j["choices"][0]["message"].get("content") or "")}
        ttft = None
        finish = None
        content = ""
        usage = None
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                continue
            try:
                c = json.loads(data)
            except json.JSONDecodeError:
                continue
            if c.get("usage"):
                usage = c["usage"]
            cs = c.get("choices") or []
            d = (cs[0] if cs else {}) or {}
            if d.get("finish_reason"):
                finish = d["finish_reason"]
            piece = (d.get("delta") or {}).get("content") or ""
            if piece:
                if ttft is None:
                    ttft = round(time.monotonic() - t, 3)
                content += piece
        total = round(time.monotonic() - t, 2)
        ctok = (usage or {}).get("completion_tokens") or max(1, len(content) // 4)
        dec = total - (ttft or total)
        return {"ttft_s": ttft, "total_s": total, "finish": finish,
                "usage": usage, "completion_tokens": ctok,
                "decode_tps": round(ctok / dec, 1) if dec > 0.5 else None,
                "content_head": content[:160]}


def do_request(docs, k, phase, n, timeout=1200):
    name, text = docs[k][n % len(docs[k])] if docs[k] else (None, "")
    th = None
    probe_res = {}

    def probe():
        time.sleep(1.5)
        try:
            probe_res.update(chat("", max_tokens=8, effort="off",
                                  timeout=1500, stream=False))
            probe_res["ok"] = True
        except Exception as e:
            probe_res["ok"] = False
            probe_res["err"] = str(e)[:150]
    th = threading.Thread(target=probe)
    th.start()
    try:
        r = chat(text, timeout=timeout)
        r.update({"t_s": now_s(), "phase": phase, "window_k": k, "doc": name})
    except Exception as e:
        r = {"t_s": now_s(), "phase": phase, "window_k": k, "doc": name,
             "err": str(e)[:300]}
        jline("errors.jsonl", r)
    th.join(timeout=1600)
    r["probe"] = probe_res
    jline("requests.jsonl", r)
    g = gpu()
    jline("post_gpu.jsonl", {"t_s": now_s(), "window_k": k,
                             "mem_mib": g.get("mem_mib"),
                             "core_c": g.get("core_c")})
    if "err" in r:
        m = r["err"].lower()
        if "out of memory" in m:
            stop["reason"] = "oom_api"
        elif "timed out" in m or "timeout" in m:
            stop["reason"] = "engine_hang"
        elif "CUDA" in r["err"]:
            n_cuda = sum(1 for e in read_errs() if "CUDA" in str(e) or
                         "err" in e and "CUDA" in str(e.get("err", "")))
            if n_cuda >= 3:
                stop["reason"] = "cuda_repeats"
    return r


def diag(tag):
    try:
        j = subprocess.run(["journalctl", "-u", "qengine-qwen4-akf", "-n",
                            "200", "--no-pager"], capture_output=True,
                           text=True, timeout=30).stdout
        open(os.path.join(OUT, "diag-%s-journal.txt" % tag), "w",
             encoding="utf-8").write(j)
        open(os.path.join(OUT, "diag-%s-nvidia.txt" % tag), "w",
             encoding="utf-8").write(subprocess.run(
            ["nvidia-smi", "--query-gpu=" + TELE_FIELDS,
             "--format=csv"], capture_output=True, text=True).stdout)
    except Exception as e:
        jline("errors.jsonl", {"t_s": now_s(), "diag_err": str(e)[:150]})


def main():
    global BASELINE
    docs = load_docs()
    # ---------- фаза 0: 0-5 мин ----------
    LOG_MARK[0] = os.path.getsize(ELOG) if os.path.exists(ELOG) else None
    threading.Thread(target=telemetry_loop, daemon=True).start()
    time.sleep(1)
    BASELINE = gpu()
    BASELINE["ram_gb"] = ram_avail()
    ver = {"unit": unit_active(), "api": api_alive(), "baseline": BASELINE}
    try:
        with urllib.request.urlopen(BASE + "/models", timeout=10) as r:
            ver["model_id"] = json.load(r)["data"][0]["id"]
    except Exception as e:
        ver["models_err"] = str(e)[:150]
    v = subprocess.run(["grep", "-h", "-m1", "QEngine 1.7.4", ELOG],
                       capture_output=True, text=True).stdout.strip()
    ver["engine_log_version"] = v[:200]
    jline("summary_parts.jsonl", {"phase0": ver})
    r0 = do_request(docs, "32K", 0, 0)
    jline("requests.jsonl", {"note": "control-32K", "ok": "err" not in r0})
    # ---------- фаза 1: 5-20 мин ----------
    n = 0
    p1_dec = []
    while not stop["reason"] and time.time() - T0 < 20 * 60:
        k = ["32K", "64K", "128K"][n % 3]
        r = do_request(docs, k, 1, n)
        if r.get("decode_tps"):
            p1_dec.append((k, r["decode_tps"]))
        n += 1
    # ---------- фаза 2: 20-40 мин ----------
    heavy = []
    for k, to in (("256K", 1500), ("384K", 1800), ("384K", 1800)):
        if stop["reason"] or time.time() - T0 >= 40 * 60:
            break
        r = do_request(docs, k, 2, 0, timeout=to)
        heavy.append({"req": k + "#" + str(len(heavy)),
                      **{x: r.get(x) for x in
                         ("ttft_s", "total_s", "finish", "usage", "decode_tps",
                          "probe", "err")}})
    # ---------- фаза 3: 40-50 мин ----------
    n3 = 0
    p3_dec = []
    while not stop["reason"] and time.time() - T0 < 50 * 60:
        r = do_request(docs, "128K", 3, n3)
        if r.get("decode_tps"):
            p3_dec.append(r["decode_tps"])
        n3 += 1
    # ---------- фаза 4: 50-60 мин ----------
    fin = None
    if not stop["reason"]:
        fin = chat("Что означает аббревиатура ПЛК? Ответь одним предложением "
                   "по-русски.", max_tokens=200, stream=False)
        fin["cyrillic"] = bool(fin and any("а" <= c.lower() <= "я"
                                           for c in fin.get("content", "")))
        fin.pop("content", None)
        jline("requests.jsonl", {"final_control": fin, "t_s": now_s()})
    # держим фазу 4 до t=60 (Z-Code-сессия оператора идёт параллельно)
    while not stop["reason"] and time.time() - T0 < DUR:
        time.sleep(5)
    # ---------- итоги ----------
    tele = []
    try:
        with open(os.path.join(OUT, "telemetry.jsonl"), encoding="utf-8") as f:
            tele = [json.loads(x) for x in f if x.strip()]
    except OSError:
        pass
    temps = [t["core_c"] for t in tele if t.get("core_c") is not None]
    memt = [t["mem_c"] for t in tele if t.get("mem_c") is not None]
    vram = [t["mem_mib"] for t in tele if t.get("mem_mib") is not None]
    reqs = []
    try:
        with open(os.path.join(OUT, "requests.jsonl"), encoding="utf-8") as f:
            reqs = [json.loads(x) for x in f if x.strip()]
    except OSError:
        pass
    rreqs = [r for r in reqs if "window_k" in r]
    ok_reqs = [r for r in rreqs if not r.get("err")]
    probes_ok = [r for r in rreqs if (r.get("probe") or {}).get("ok")]
    d1 = [x for _, x in p1_dec]
    d1_128 = [x for k, x in p1_dec if k == "128K"]
    tok384 = [(h.get("usage") or {}).get("prompt_tokens") for h in heavy
              if h["req"].startswith("384K")]
    tok384 = [t for t in tok384 if t]
    mem_end = vram[-10:] if vram else []
    degrades = []
    if d1_128 and p3_dec:
        a = sum(d1_128) / len(d1_128)
        b = sum(p3_dec) / len(p3_dec)
        degrades.append({"128K_фаза1": round(a, 1), "128K_фаза3": round(b, 1),
                         "deltа_pct": round((b / a - 1) * 100, 1)})
    checks = {
        "c1_all_requests_ok": len(rreqs) == len(ok_reqs),
        "c2_384k_actual_tokens": bool(tok384) and max(tok384) >= 380_000,
        "c3_no_cuda_oom": not any(
            any(k in str(e) for k in ("CUDA error", "out of memory",
                                      "illegal memory"))
            for e in read_errs()) and "oom" not in str(stop["reason"]),
        "c4_no_mem_leak": bool(mem_end) and bool(vram) and (max(mem_end) - min(vram[:20] or vram) < 1200),
        "c5_no_degradation>10pct": all(abs(d.get("deltа_pct", 0)) <= 10 for d in degrades),
        "c6_api_alive": (api_alive().get("api") is True),
        "c7_zcode": None,  # заполняет оператор итоговой Z-Code проверкой (50-60 мин)
        "c8_temp<=70": bool(temps) and max(temps) < 70.0,
    }
    summary = {
        "duration_s": round(time.time() - T0),
        "stop_reason": stop["reason"],
        "phase_counts": {
            "1_requests": len([r for r in rreqs if r.get("phase") == 1]),
            "2_heavy": heavy,
            "3_128k": len([r for r in rreqs if r.get("phase") == 3]),
        },
        "requests_total": len(rreqs), "requests_ok": len(ok_reqs),
        "probes_ok": len(probes_ok),
        "max_core_c": max(temps) if temps else None,
        "max_memjunction_c": max(memt) if memt else "N/A (GeForce: нет сенсора)",
        "max_vram_mib": max(vram) if vram else None,
        "baseline": BASELINE,
        "heavy": heavy,
        "tok384_actual": tok384,
        "degradation": degrades,
        "checks": checks,
        "tele_samples": len(tele),
    }
    with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    diag("final")
    status = "PASS" if all(v is not False for v in checks.values()) and \
        not stop["reason"] else ("STOPPED:" + str(stop["reason"]))
    open(os.path.join(ROOT, "ct131-load60.flag"), "w",
         encoding="utf-8").write(
        "LOAD60_DONE %s status=%s reqs=%s/%s maxT=%s stop=%s\n" % (
            time.strftime("%F %H:%M"), status, len(ok_reqs), len(rreqs),
            summary["max_core_c"], stop["reason"]))
    print("LOAD60", status)


if __name__ == "__main__":
    main()
