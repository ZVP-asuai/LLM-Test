#!/usr/bin/env python3
"""lc-runner.py v3 — Benchmark Runner (CT128-QE-FINAL-v1).

v3 (QE-FINAL):
- reasoning_value берётся СТРОГО из конфига движка; паспорт run.json пишет
  фактическое значение (исправлено расхождение xhigh/high серии QE-OPT);
- TempWatch дописывает temperature.memory (hotspot/junction);
- параллельно telemetry.sh запускается qf_tele.sh (PCIe rx/tx, CPU%, RAM);
- после каждого запроса из лога движка вырезается последняя строка
  SpecDecoding metrics (acceptance) — в rec["spec_last"];
- rec["reasoning_excerpt"] — начало reasoning для токен-статистики;
- warm_leak: cached_tokens > 0 на «холодном» прогоне помечается в rec.

Читает prompt-файлы (не агент!) и шлёт их напрямую в localhost API одного
движка. Собирает streaming-метрики (ttft_engine, ttft_visible, total, usage),
телеметрию (включая энергоintegral J и максимум температуры), ответы; scorer
проверяет качество по answer-key. Полный prompt в результаты не кладётся.

v2 (замечания контролёра):
- /tmp/tele.stop ПЕРЕД запуском телеметрии удаляется (telemetry.sh крутится,
  пока файла нет); после прогона создаётся — останов;
- независимый watchdog GPU: опрос раз в 2 с, фиксация max температуры,
  энергии (sum power*dt) и мощности; при температуре > 70 °C испытание
  останавливается (ostats aborted_overheat) и движок гасится;
- ответ модели = ТОЛЬКО видимый content; reasoning в скоринг не попадает;
- resume: достоверные записи (status ok, sha совпадает с текущим корпусом)
  не повторяются; --only-tasks ограничивает этап (A: lc01+lc06);
- бюджет старта (readiness + 1 рестарт + warmup) = 15 мин, затем статус failed;
- в run.json фиксируются фактические условия (что из payload реально ушёл)
  и строки лога движка про speculation (подтверждение spec off / on).
"""
import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qf_scorer  # noqa: E402

LAB = "/root/lab-20261206"
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
OVERHEAT_C = 70.0
TELE_STOP = "/tmp/tele.stop"


def http_json(url, payload=None, timeout=60, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class TempWatch(threading.Thread):
    """Watchdog GPU: температура/мощность/VRAM раз в period с.
    overheat=True при любом sample > OVERHEAT_C (мягкая остановка после
    текущего запроса; сервер гасится в конце)."""

    def __init__(self, period=2.0):
        super().__init__(daemon=True)
        self.period = period
        self.samples = []
        self.overheat = False
        self.max_temp = 0.0
        self.stop_flag = threading.Event()

    def run(self):
        while not self.stop_flag.is_set():
            try:
                out = subprocess.check_output(
                    ["nvidia-smi",
                     "--query-gpu=power.draw,temperature.gpu,temperature.memory,"
                     "memory.used,clocks.sm",
                     "--format=csv,noheader,nounits"], text=True, timeout=5)
                vals = out.strip().splitlines()[0].split(",")
                def f(i):
                    v = vals[i].strip()
                    return float(v) if v not in ("N/A", "N/A.", "") else None
                pw, tc, mtc, mi, sm = f(0), f(1), f(2), f(3), f(4)
                if pw is None or tc is None:
                    self.stop_flag.wait(self.period)
                    continue
                e = time.time()
                self.samples.append((e, pw, tc, mtc, mi, sm))
                if tc > self.max_temp:
                    self.max_temp = tc
                if tc > OVERHEAT_C:
                    self.overheat = True
            except Exception:
                pass
            self.stop_flag.wait(self.period)

    def window(self, t0, t1):
        ss = [s for s in self.samples if t0 - 0.5 <= s[0] <= t1 + 0.5]
        if not ss:
            return {}
        mt = [s[3] for s in ss if s[3] is not None]
        return {"avg_power_w": round(sum(s[1] for s in ss) / len(ss), 1),
                "max_temp_c": max(s[2] for s in ss),
                "max_memtemp_c": max(mt) if mt else None,
                "max_used_mib": max(s[4] for s in ss if s[4] is not None)
                if any(s[4] is not None for s in ss) else None,
                "max_sm_mhz": max([s[5] for s in ss if s[5] is not None] or [None])
                if any(s[5] is not None for s in ss) else None,
                "gpu_energy_j": round(sum(s[1] * self.period for s in ss))}


class EngineHandle:
    def __init__(self, cfg, logpath):
        self.cfg = cfg
        self.logpath = logpath
        self.log = None
        self.proc = None

    def start(self):
        env = dict(os.environ)
        env.update(self.cfg.get("env", {}))
        self.log = open(self.logpath, "a", encoding="utf-8")
        self.proc = subprocess.Popen(
            ["bash", "-c", self.cfg["start"]], stdout=self.log,
            stderr=subprocess.STDOUT, preexec_fn=os.setsid, env=env, cwd=LAB)

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        if self.cfg.get("stop_cmd"):
            subprocess.run(["bash", "-c", self.cfg["stop_cmd"]],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if self.proc and self.alive():
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
            for _ in range(30):
                if not self.alive():
                    break
                time.sleep(1)
            if self.alive():
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
        time.sleep(4)

    def tail(self, n=40):
        try:
            with open(self.logpath, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            return "".join(lines[-n:])
        except OSError:
            return ""

    def log_size(self):
        try:
            return os.path.getsize(self.logpath)
        except OSError:
            return 0

    def read_from(self, pos):
        """Новые байты лога движка после позиции pos (для spec-метрик запроса)."""
        try:
            with open(self.logpath, "r", encoding="utf-8", errors="replace") as f:
                f.seek(pos)
                return f.read()
        except OSError:
            return ""


def parse_spec_last(text):
    """Последняя строка SpecDecoding metrics в тексте окна запроса."""
    import re as _re
    out = {}
    for ln in text.splitlines():
        if "SpecDecoding metrics" in ln:
            m1 = _re.search(r"Mean acceptance length:\s*([\d.]+)", ln)
            m2 = _re.search(r"acceptance rate:\s*([\d.]+)%", ln)
            m3 = _re.search(r"Accepted:\s*(\d+) tokens,\s*Drafted:\s*(\d+)", ln)
            if m1:
                out["mean_accept_len"] = float(m1.group(1))
            if m2:
                out["accept_pct"] = float(m2.group(1))
            if m3:
                out["accepted_tokens"] = int(m3.group(1))
                out["drafted_tokens"] = int(m3.group(2))
    return out or None


class StreamResult:
    pass


def config_problems(evi, cfg):
    """ТЗ §5.2: сверка фактических строк движка с ожидаемой конфигурацией.

    Возвращает список проблем ([] = конфигурация подтверждена логом)."""
    txt = "\n".join(evi).lower()
    env = {k: str(v) for k, v in (cfg.get("env") or {}).items()}
    st = cfg.get("start", "")
    for k in ("FLASH_KV_BITS", "FLASH_DFLASH"):   # env может быть в start-строке
        if k not in env:
            m = re.search(r"%s=(\S+)" % k, st)
            if m:
                env[k] = m.group(1)
    envline = next((e.lower() for e in evi
                    if e.lower().lstrip().startswith("env:")), None)
    probs = []
    want_kv4 = env.get("FLASH_KV_BITS") == "4"
    if want_kv4:
        if "4-bit" not in txt:
            probs.append("FLASH_KV_BITS=4, но в логе нет строки '4-bit K / V cache'")
        if envline is not None and "flash_kv_bits=4" not in envline:
            probs.append("в env-строке лога нет FLASH_KV_BITS=4")
    else:
        if "4-bit" in txt:
            probs.append("KV4 не задан, но в логе есть '4-bit K / V cache'")
    want_dflash = env.get("FLASH_DFLASH") != "0"
    drafter = "dflash2 drafter:" in txt
    if want_dflash and not drafter:
        probs.append("ожидался DFlash2 (auto), но в логе нет 'DFlash2 drafter:'")
    if not want_dflash and drafter:
        probs.append("FLASH_DFLASH=0, но в логе есть 'DFlash2 drafter:'")
    return probs


def stream_chat(base, payload, key_hdr, timeout):
    r = StreamResult()
    t0 = time.monotonic()
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": "Bearer " + key_hdr}
                                             if key_hdr else {})})
    r.reasoning_parts, r.content_parts, r.usage = [], [], None
    r.ttft_engine = r.ttft_visible = r.total = None
    r.finish_reason = None
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            if chunk.get("error"):
                raise RuntimeError("stream error: %s" % json.dumps(chunk["error"])[:300])
            if chunk.get("usage"):
                r.usage = chunk["usage"]
            ch = (chunk.get("choices") or [{}])[0]
            if ch.get("finish_reason"):
                r.finish_reason = ch["finish_reason"]
            delta = ch.get("delta") or {}
            piece = delta.get("content") or ""
            rz = delta.get("reasoning") or delta.get("reasoning_content") or ""
            now = time.monotonic()
            if (rz or piece) and r.ttft_engine is None:
                r.ttft_engine = now - t0
            if piece and r.ttft_visible is None:
                r.ttft_visible = now - t0
            if rz:
                r.reasoning_parts.append(rz)
            if piece:
                r.content_parts.append(piece)
        r.total = time.monotonic() - t0
    r.reasoning = "".join(r.reasoning_parts)
    r.content = "".join(r.content_parts)
    return r


def build_payload(cfg, model, content, max_tokens, drop=()):
    p = {"model": model, "stream": True, "temperature": 0.0, "top_p": 1.0,
         "max_tokens": max_tokens,
         "messages": [{"role": "user", "content": content}]}
    rf = cfg.get("reasoning_field", "reasoning_effort")
    if "reasoning_effort" not in drop:
        if rf == "reasoning_effort":
            p["reasoning_effort"] = cfg.get("reasoning_value", "high")
        elif rf == "chat_template_kwargs":
            p["chat_template_kwargs"] = {"reasoning_effort":
                                         cfg.get("reasoning_value", "high")}
    if cfg.get("stream_options", True) and "stream_options" not in drop:
        p["stream_options"] = {"include_usage": True}
    if cfg.get("tool_choice_none", True) and "tool_choice" not in drop:
        p["tool_choice"] = "none"
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--engines", default="/root/qefinal/engines.json")
    ap.add_argument("--prompts", default="/root/qefinal/prompts")
    ap.add_argument("--outdir", default="/root/qefinal/results")
    ap.add_argument("--tasks", default="/root/qefinal/tasks.json")
    ap.add_argument("--only-tasks", default="",
                    help="csv id задач этого этапа; пусто = все")
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--startup-budget-s", type=int, default=900,
                    help="лимит на readiness+рестарт+warmup (правило 15 минут)")
    args = ap.parse_args()

    eng_doc = json.load(open(args.engines))
    eng_bs = eng_doc.get("benchmark_id", "CT128-QE-FINAL-v1")
    engines = {e["id"]: e for e in eng_doc["engines"]}
    cfg = engines[args.engine]
    tasks_all = json.load(open(args.tasks))["tasks"]
    tasks = {t["id"]: t for t in tasks_all}
    only = [x.strip() for x in args.only_tasks.split(",") if x.strip()]
    gmeta = json.load(open(args.prompts + "/gen-meta.json"))
    pmeta = {p["file"]: p for p in gmeta["prompts"]}
    order = [(t["id"], r) for t in tasks_all if not only or t["id"] in only
             for r in (0, 1)]

    eroot = os.path.join(args.outdir, args.engine)
    os.makedirs(eroot, exist_ok=True)
    raw_path = os.path.join(eroot, "raw.jsonl")
    key_hdr = ""
    if cfg.get("api_key_file"):
        key_hdr = open(cfg["api_key_file"]).read().strip()
    hdr = {"Authorization": "Bearer " + key_hdr} if key_hdr else None
    base = "http://127.0.0.1:%s/v1" % cfg["port"]

    # resume: ok-записи с sha текущего корпуса не повторяем
    done = {}
    if not args.no_resume and os.path.exists(raw_path):
        for line in open(raw_path, encoding="utf-8"):
            try:
                j = json.loads(line)
            except json.JSONDecodeError:
                continue
            if j.get("status") != "ok" or not j.get("file"):
                continue
            f = os.path.join(args.prompts, j["file"])
            if not os.path.exists(f):
                continue
            sha = hashlib.sha256(open(f, encoding="utf-8").read().encode()).hexdigest()
            if sha == j.get("sha256") and pmeta.get(j["file"], {}).get("sha256") == sha:
                done[(j["task_id"], j["repeat_id"])] = j
    pending = [(t, r) for (t, r) in order if (t, r) not in done]
    print("RESUME done=%d pending=%d" % (len(done), len(pending)), flush=True)

    gpu_id = ""
    try:
        gpu_id = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=uuid,driver_version",
             "--format=csv,noheader"], text=True).strip()
    except Exception:
        pass

    eng = EngineHandle(cfg, os.path.join(eroot, "server.log"))
    t_start = time.time()
    notes = []
    if not pending:
        print("ALL_DONE (resume) %s" % args.engine, flush=True)
        status = "ok"
        model_id = cfg.get("model") or "x"
        d = None
    else:
        eng.start()
        # readiness с общим бюджетом (правило 15 минут) и одной перезагрузкой
        ready, d = False, None
        died_restarts = 0
        while time.time() - t_start < args.startup_budget_s:
            try:
                d = http_json(base + "/models", timeout=5, headers=hdr)
                if d.get("data"):
                    ready = True
                    break
            except Exception:
                pass
            if not eng.alive():
                died_restarts += 1
                if died_restarts >= 2:
                    break
                notes.append("readiness: server died, restart x1")
                eng.start()
            time.sleep(2)
    if pending and not ready:
        os.makedirs(os.path.join(eroot, "errors"), exist_ok=True)
        open(os.path.join(eroot, "errors", "startup.txt"), "w").write(
            "startup_budget=%ss died_restarts=%d\n" % (args.startup_budget_s,
                                                       died_restarts) + eng.tail(80))
        eng.stop()
        print(json.dumps({"engine": args.engine, "status": "failed",
                          "reason": "readiness",
                          "startup_s": round(time.time() - t_start)},
                         ensure_ascii=False), flush=True)
        return

    model_id = cfg.get("model") or (d["data"][0]["id"] if d and d.get("data") else "x")
    warm_ok, warm_drop = True, set()
    # warm-up: HTTP 503 "model is still loading" — НЕ фатален, ждём до бюджета
    tries = 0
    while pending and tries < 200:
        tries += 1
        try:
            sr = stream_chat(base, build_payload(cfg, model_id,
                             "Сколько будет 2+2? Ответь одним словом.", 32,
                             warm_drop), key_hdr, 600)
            if sr.content or sr.reasoning:
                break
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:200]
            if e.code in (429, 500, 502, 503) and (
                    "loading" in body.lower() or "warmup" in body.lower()):
                if not eng.alive():
                    warm_ok = False
                    notes.append("warmup: server died while loading")
                    break
                if time.time() - t_start >= args.startup_budget_s:
                    warm_ok = False
                    notes.append("warmup: still loading, budget exceeded")
                    break
                time.sleep(10)
                continue
            dropped = False
            for fld in ("tool_choice", "stream_options", "reasoning_effort"):
                if fld in body and fld not in warm_drop:
                    warm_drop.add(fld)
                    notes.append("warmup: dropped %s (http %s)" % (fld, e.code))
                    dropped = True
                    break
            if not dropped:
                notes.append("warmup_http_%s:%s" % (e.code, body[:120]))
                warm_ok = False
                break
        except Exception as e2:
            notes.append("warmup_err:%s" % str(e2)[:120])
            time.sleep(10)
        if time.time() - t_start >= args.startup_budget_s:
            warm_ok = False
            notes.append("warmup: startup budget exceeded")
            break
    if pending and not warm_ok:
        os.makedirs(os.path.join(eroot, "errors"), exist_ok=True)
        open(os.path.join(eroot, "errors", "warmup.txt"), "w").write(
            "\n".join(notes) + "\n" + eng.tail(80))
        eng.stop()
        print(json.dumps({"engine": args.engine, "status": "failed",
                          "reason": "warmup", "notes": notes[:3]}), flush=True)
        return
    if pending:
        print("WARMUP=ok model_id=%s startup_s=%d" % (
            model_id, round(time.time() - t_start)), flush=True)

    tele, tele2, watch = None, None, None
    status = "ok"
    if pending:
        # телеметрия: стоп-файл УДАЛЯЕМ перед стартом (цикл telemetry.sh —
        # "пока файла нет"), создаём после прогона
        try:
            if os.path.exists(TELE_STOP):
                os.remove(TELE_STOP)
            env = dict(os.environ, TELEMETRY_FLAG=TELE_STOP)
            eroot_abs = os.path.abspath(eroot)
            tele = subprocess.Popen(["bash", "-c",
                                     "./telemetry.sh %s" % os.path.join(eroot_abs, "telemetry.csv")],
                                    cwd=LAB, env=env,
                                    stdout=open(os.path.join(eroot, "telemetry.log"), "w"),
                                    stderr=subprocess.STDOUT)
            tele2 = subprocess.Popen(
                ["bash", "-c", "%s %s" % (os.path.join(TOOLS_DIR, "qf_tele.sh"),
                                          os.path.join(eroot_abs, "tele2.csv"))],
                env=env,
                stdout=open(os.path.join(eroot, "tele2.log"), "w"),
                stderr=subprocess.STDOUT)
        except Exception:
            notes.append("telemetry_start_fail")
        watch = TempWatch()
        watch.start()

    fail_streak = 0
    with open(raw_path, "a", encoding="utf-8") as rawf:
        for (tid, r) in pending:
            fname = "%s-r%d.txt" % (tid, r)
            content = open(os.path.join(args.prompts, fname), encoding="utf-8").read()
            sha = hashlib.sha256(content.encode()).hexdigest()
            rec = {"engine_id": args.engine, "task_id": tid, "repeat_id": r,
                   "file": fname, "sha256": sha, "sha_matches_gen": (
                       pmeta.get(fname, {}).get("sha256") == sha),
                   "gen_tokens_with_template": pmeta.get(fname, {}).get(
                       "verified_tokens_with_template")}
            drop = set(warm_drop)
            ok = False
            spec_txt = ""
            for attempt in range(3):
                payload = build_payload(cfg, model_id, content,
                                        tasks[tid]["max_tokens"], drop)
                try:
                    log_pos = eng.log_size()
                    r0 = time.time()
                    sr = stream_chat(base, payload, key_hdr,
                                     cfg.get("timeout_s", 1800))
                    r1 = time.time()
                    spec_txt = eng.read_from(log_pos)
                    ok = True
                    break
                except urllib.error.HTTPError as e:
                    body = e.read().decode(errors="replace")[:300]
                    fatal = True
                    for fld in ("tool_choice", "stream_options", "reasoning_effort"):
                        if fld in body and fld not in drop:
                            drop.add(fld)
                            notes.append("%s: dropped %s (http %s)" % (fname, fld, e.code))
                            fatal = False
                            break
                    if fatal:
                        rec["error"] = "http_%s:%s" % (e.code, body[:200])
                        break
                except Exception as e:
                    rec["error"] = "conn:%s" % str(e)[:200]
                    break
            if not ok:
                rec["status"] = "error"
                fail_streak += 1
                os.makedirs(os.path.join(eroot, "errors"), exist_ok=True)
                open(os.path.join(eroot, "errors", fname + ".txt"), "w").write(
                    json.dumps(rec, ensure_ascii=False) + "\n" + eng.tail(40))
            else:
                usage = sr.usage or {}
                pt = usage.get("prompt_tokens")
                ct = usage.get("completion_tokens")
                rec.update({
                    "status": "ok", "usage": usage,
                    "t_start_epoch": round(r0, 2), "t_end_epoch": round(r1, 2),
                    "ttft_engine_s": round(sr.ttft_engine, 3) if sr.ttft_engine else None,
                    "ttft_visible_s": round(sr.ttft_visible, 3) if sr.ttft_visible else None,
                    "total_s": round(sr.total, 3),
                    "effective_prefill_tps": (round(pt / sr.ttft_engine, 1)
                                              if pt and sr.ttft_engine else None),
                    "decode_tps": (round(ct / (sr.total - sr.ttft_engine), 1)
                                   if ct and sr.ttft_engine and sr.total > sr.ttft_engine
                                   else None),
                    "cached_tokens": (usage.get("prompt_tokens_details") or {}).get(
                        "cached_tokens"),
                    "warm_leak": ((usage.get("prompt_tokens_details") or {}).get(
                        "cached_tokens") or 0) > 0,
                    "reasoning_chars": len(sr.reasoning),
                    "content_chars": len(sr.content),
                    "reasoning_excerpt": sr.reasoning[:4000],
                    # ТЗ §5.1: фактический reasoning_effort каждого запроса
                    "reasoning_effort_sent": (cfg.get("reasoning_value", "high")
                                              if "reasoning_effort" not in drop
                                              else "DROPPED"),
                    "finish_reason": sr.finish_reason,
                    "answer": sr.content,  # только видимый ответ
                    "spec_last": parse_spec_last(spec_txt),
                    "gpu": watch.window(r0, r1) if watch else {},
                })
                if pt is None or ct is None:
                    rec["status"] = "incomplete"
                    rec["incomplete_reason"] = "no usage"
                elif not sr.content.strip():
                    rec["status"] = "incomplete"
                    rec["incomplete_reason"] = "no visible content"
                elif sr.finish_reason == "length":
                    rec["status"] = "incomplete"
                    rec["incomplete_reason"] = "truncated at max_tokens"
                fail_streak = 0
            rawf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            rawf.flush()
            print("%s r%d: %s ttft=%s prefill=%s decode=%s total=%s cached=%s" % (
                tid, r, rec.get("status"), rec.get("ttft_engine_s"),
                rec.get("effective_prefill_tps"), rec.get("decode_tps"),
                rec.get("total_s"), rec.get("cached_tokens")), flush=True)
            if fail_streak >= 3:
                status = "failed"
                notes.append("3 подряд ошибок API — останов движка")
                break
            if watch and watch.overheat:
                status = "aborted_overheat"
                notes.append("GPU > %.0f °C — испытание остановлено" % OVERHEAT_C)
                break

    if tele:
        open(TELE_STOP, "w").close()
        try:
            tele.wait(timeout=20)
        except Exception:
            tele.kill()
    if tele2:
        try:
            tele2.wait(timeout=20)
        except Exception:
            tele2.kill()
    if watch:
        watch.stop_flag.set()

    # скоринг по всем ok-записям (в т.ч. восстановленным resume)
    scores = {}
    try:
        ans = {}
        for line in open(raw_path, encoding="utf-8"):
            j = json.loads(line)
            if j.get("status") == "ok" and (j.get("answer") or "").strip():
                ans[(j["task_id"], j["repeat_id"])] = j["answer"]
        for (tid, r), text in ans.items():
            scores["%s-r%d" % (tid, r)] = qf_scorer.score_task(tid, text)
        json.dump(scores, open(os.path.join(eroot, "scores.json"), "w"),
                  ensure_ascii=False, indent=1)
    except Exception as e:
        notes.append("scorer_err:%s" % str(e)[:160])

    # подтверждение speculation из лога движка
    spec_lines = []
    try:
        for ln in eng.tail(400).splitlines():
            if any(k in ln.lower() for k in ("spec", "mtp", "draft", "snapshot")):
                spec_lines.append(ln[:200])
            if len(spec_lines) >= 6:
                break
    except Exception:
        pass

    eng.stop()
    conditions_final = {"temperature": 0, "top_p": 1,
                        "reasoning_effort": (cfg.get("reasoning_value", "high")
                                             if "reasoning_effort" not in warm_drop
                                             else "DROPPED"),
                        "tool_choice": "none" if "tool_choice" not in warm_drop else "DROPPED",
                        "stream_options": "DROPPED" if "stream_options" in warm_drop else "include_usage"}
    # паспорт конфигурации: строки движка про контекст/KV/reasoning/vision/drafter
    evi = []
    try:
        for ln in eng.tail(500).splitlines():
            low = ln.lower()
            if any(k in low for k in ("context:", "kv pool", "reasoning effort probe",
                                      "vision", "drafter", "max-ctx", "max ctx",
                                      "kv bits", "4-bit", "fp8", "env:")):
                evi.append(ln[:300])
            if len(evi) >= 14:
                break
    except Exception:
        pass
    probs = config_problems(evi, cfg)   # ТЗ §5.2: недействительный тест при
    if probs and status == "ok":        # неприменённой обязательной настройке
        status = "invalid_config"
    notes.extend(probs)
    run = {"benchmark_id": eng_bs, "runner": "lc-runner.py/3.1",
           "engine_id": args.engine, "group": cfg.get("group", "strict"),
           "status": status, "model_id_at_api": model_id,
           "start_cmd": cfg["start"], "env": cfg.get("env", {}),
           "port": cfg["port"], "context": cfg.get("context", 262144),
           "engine_startup_evidence": evi,
           "config_check": probs,
           "sampling": {"temperature": 0, "top_p": 1},
           "conditions_final": conditions_final,
           "speculative_expected": cfg.get("speculative", "off"),
           "spec_log_lines": spec_lines,
           "startup_s": round(time.time() - t_start),
           "gpu_id": gpu_id,
           "gpu_watch": ({"max_temp_c": watch.max_temp, "overheat": watch.overheat}
                        if watch else {}),
           "weights": cfg.get("weights", "UD-IQ4_XS 513d029c…"),
           "kv_note": cfg.get("kv_note", ""),
           "metrics_source": {"tokens": "engine usage (native)",
                              "timings": "client SSE",
                              "power_temp": "nvidia-smi 2s watchdog + telemetry.sh 1s"},
           "notes": notes, "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    json.dump(run, open(os.path.join(eroot, "run.json"), "w"),
              ensure_ascii=False, indent=1)
    with open(os.path.join(eroot, "prompt-sha256.txt"), "w") as f:
        for fname, pm in pmeta.items():
            f.write("%s  %s\n" % (pm["sha256"], fname))
    print("ENGINE_DONE %s %s" % (args.engine, status), flush=True)


if __name__ == "__main__":
    main()
