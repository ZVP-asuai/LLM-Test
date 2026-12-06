#!/usr/bin/env python3
"""lc-runner.py — CT128-QWEN4-LC128K-v1 Benchmark Runner.

Читает 12 prompt-файлов (не агент!) и шлёт их напрямую в localhost API одного
движка. Собирает streaming-метрики (ttft_engine, ttft_visible, total, usage),
телеметрию, ответы; scorer проверяет качество по answer-key. Полный prompt в
результаты не кладётся — только sha256 и токены.

Один движок = один запуск: сервер поднимается, warm-up, 12 запросов, скоринг,
сервер останавливается. Ошибки: диагностика + 1 рестарт + 1 smoke (в рамках
конфига), дальше — статус failed/incomplete и уход.
"""
import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lc_scorer  # noqa: E402

LAB = "/root/lab-20261206"


def http_json(url, payload=None, timeout=60, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class EngineHandle:
    def __init__(self, cfg, logpath):
        self.cfg = cfg
        self.log = open(logpath, "a", encoding="utf-8")
        self.proc = None

    def start(self):
        env = dict(os.environ)
        env.update(self.cfg.get("env", {}))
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
            with open(self.log.name, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            return "".join(lines[-n:])
        except OSError:
            return ""


class StreamResult:
    pass


def stream_chat(base, payload, key_hdr, timeout):
    """POST стриминга; возвращает StreamResult с таймингами и текстами."""
    r = StreamResult()
    t0 = time.monotonic()
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": "Bearer " + key_hdr}
                                             if key_hdr else {})})
    r.reasoning_parts, r.content_parts, r.usage = [], [], None
    r.ttft_engine = r.ttft_visible = r.total = None
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        buf_reason = ""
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
    if rf == "reasoning_effort" and "reasoning_effort" not in drop:
        p["reasoning_effort"] = cfg.get("reasoning_value", "high")
    elif rf == "chat_template_kwargs" and "reasoning_effort" not in drop:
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
    ap.add_argument("--engines", default="/root/lc128k/engines.json")
    ap.add_argument("--prompts", default="/root/lc128k/prompts")
    ap.add_argument("--outdir", default="/root/lc128k/results")
    ap.add_argument("--tasks", default="/root/lc128k/tasks.json")
    args = ap.parse_args()

    engines = {e["id"]: e for e in json.load(open(args.engines))["engines"]}
    cfg = engines[args.engine]
    tasks = {t["id"]: t for t in json.load(open(args.tasks))["tasks"]}
    gmeta = json.load(open(args.prompts + "/gen-meta.json"))
    pmeta = {p["file"]: p for p in gmeta["prompts"]}
    order = [(t["id"], r) for t in json.load(open(args.tasks))["tasks"] for r in (0, 1)]

    eroot = os.path.join(args.outdir, args.engine)
    os.makedirs(eroot, exist_ok=True)
    raw_path = os.path.join(eroot, "raw.jsonl")
    key_hdr = ""
    if cfg.get("api_key_file"):
        key_hdr = open(cfg["api_key_file"]).read().strip()
    base = "http://127.0.0.1:%s/v1" % cfg["port"]

    gpu = ""
    try:
        gpu = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=uuid,driver_version,clocks_throttle_reasons.active",
             "--format=csv,noheader"], text=True).strip()
    except Exception:
        pass

    eng = EngineHandle(cfg, os.path.join(eroot, "server.log"))
    eng.start()
    status, notes = "ok", []
    ready = False
    for _ in range(cfg.get("readiness_s", 1800) // 2):
        try:
            d = http_json(base + "/models", timeout=5,
                          headers={"Authorization": "Bearer " + key_hdr} if key_hdr else None)
            if d.get("data"):
                ready = True
                break
        except Exception:
            pass
        if not eng.alive():
            break
        time.sleep(2)
    if not ready:
        # 1 попытка исправления: рестарт + smoke
        notes.append("readiness_fail; restart x1")
        eng.stop()
        eng.start()
        for _ in range(cfg.get("readiness_s", 1800) // 2):
            try:
                d = http_json(base + "/models", timeout=5,
                              headers={"Authorization": "Bearer " + key_hdr} if key_hdr else None)
                if d.get("data"):
                    ready = True
                    break
            except Exception:
                pass
            time.sleep(2)
    if not ready:
        os.makedirs(os.path.join(eroot, "errors"), exist_ok=True)
        open(os.path.join(eroot, "errors", "startup.txt"), "w").write(eng.tail(80))
        eng.stop()
        print(json.dumps({"engine": args.engine, "status": "failed",
                          "reason": "readiness"}), flush=True)
        return

    model_id = cfg.get("model") or (d["data"][0]["id"] if d and d.get("data") else "x")
    # warm-up (не входит в результаты)
    warm_ok = False
    warm_drop = set()
    for _ in range(20):
        try:
            sr = stream_chat(base, build_payload(cfg, model_id,
                             "Сколько будет 2+2? Ответь одним словом.", 32,
                             warm_drop), key_hdr, 600)
            if sr.content or sr.reasoning:
                warm_ok = True
                break
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:200]
            dropped = False
            for fld in ("tool_choice", "stream_options", "reasoning_effort"):
                if fld in body and fld not in warm_drop:
                    warm_drop.add(fld)
                    notes.append("warmup: dropped %s (http %s)" % (fld, e.code))
                    dropped = True
                    break
            if not dropped:
                notes.append("warmup_http_%s:%s" % (e.code, body[:120]))
                break
        except Exception as e2:
            notes.append("warmup_err:%s" % str(e2)[:120])
            time.sleep(10)
    print("WARMUP=%s model_id=%s" % (warm_ok, model_id), flush=True)
    if not warm_ok:
        os.makedirs(os.path.join(eroot, "errors"), exist_ok=True)
        open(os.path.join(eroot, "errors", "warmup.txt"), "w").write(
            "\n".join(notes) + "\n" + eng.tail(80))
        eng.stop()
        print(json.dumps({"engine": args.engine, "status": "failed",
                          "reason": "warmup", "notes": notes[:3]}), flush=True)
        return

    # телеметрия
    tele = None
    try:
        open("/tmp/tele.stop", "w").close()
        env = dict(os.environ, TELEMETRY_FLAG="/tmp/tele.stop")
        tele = subprocess.Popen(["bash", "-c",
                                 "./telemetry.sh %s" % os.path.join(eroot, "telemetry.csv")],
                                cwd=LAB, env=env,
                                stdout=open(os.path.join(eroot, "telemetry.log"), "w"),
                                stderr=subprocess.STDOUT)
    except Exception:
        notes.append("telemetry_start_fail")

    fail_streak = 0
    with open(raw_path, "a", encoding="utf-8") as rawf:
        for (tid, r) in order:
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
            for attempt in range(3):  # до 2 адаптаций payload
                payload = build_payload(cfg, model_id, content,
                                        tasks[tid]["max_tokens"], drop)
                try:
                    sr = stream_chat(base, payload, key_hdr,
                                     cfg.get("timeout_s", 1800))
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
                    "reasoning_chars": len(sr.reasoning),
                    "content_chars": len(sr.content),
                    "answer": sr.content if sr.content.strip() else sr.reasoning,
                })
                if pt is None or ct is None:
                    rec["status"] = "incomplete"
                    rec["incomplete_reason"] = "no usage"
                fail_streak = 0
            rawf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            rawf.flush()
            print("%s r%d: %s ttft=%s prefill=%s decode=%s total=%s" % (
                tid, r, rec.get("status"), rec.get("ttft_engine_s"),
                rec.get("effective_prefill_tps"), rec.get("decode_tps"),
                rec.get("total_s")), flush=True)
            if fail_streak >= 3:
                status = "failed"
                notes.append("3 подряд ошибок API — останов движка")
                break

    try:
        open("/tmp/tele.stop", "w").close()
        if tele:
            tele.wait(timeout=20)
    except Exception:
        pass

    # скоринг
    scores = {}
    try:
        ans = {}
        for line in open(raw_path, encoding="utf-8"):
            j = json.loads(line)
            if j.get("status") == "ok" and j.get("answer"):
                ans[(j["task_id"], j["repeat_id"])] = j["answer"]
        for (tid, r), text in ans.items():
            scores["%s-r%d" % (tid, r)] = lc_scorer.score_task(tid, text)
        json.dump(scores, open(os.path.join(eroot, "scores.json"), "w"),
                  ensure_ascii=False, indent=1)
    except Exception as e:
        notes.append("scorer_err:%s" % str(e)[:160])

    eng.stop()
    run = {"benchmark_id": "CT128-QWEN4-LC128K-v1", "engine_id": args.engine,
           "group": cfg.get("group", "strict"), "status": status,
           "model_id_at_api": model_id, "start_cmd": cfg["start"],
           "env": cfg.get("env", {}), "port": cfg["port"],
           "context": 262144, "sampling": {"temperature": 0, "top_p": 1},
           "reasoning": {"effort": "high", "field": cfg.get("reasoning_field")},
           "speculative": "off", "gpu": gpu,
           "weights": "UD-IQ4_XS 513d029c…",
           "kv_note": cfg.get("kv_note", ""),
           "notes": notes, "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    json.dump(run, open(os.path.join(eroot, "run.json"), "w"),
              ensure_ascii=False, indent=1)
    with open(os.path.join(eroot, "prompt-sha256.txt"), "w") as f:
        for fname, pm in pmeta.items():
            f.write("%s  %s\n" % (pm["sha256"], fname))
    print("ENGINE_DONE %s %s" % (args.engine, status), flush=True)


if __name__ == "__main__":
    main()
