#!/usr/bin/env python3
"""qf_verify.py — паспорт финальной конфигурации + A/B high-vs-xhigh.

1) стартует движок из engines.json;
2) вытаскивает из server.log строки-доказательства (context/KV/reasoning
   probe/vision/drafter/accept);
3) шлёт ОДИН и тот же prompt трижды: reasoning_effort=off/high/xhigh
   (ТЗ §5.1 — проверка уровней); считает reasoning/visible токены
   (tokenizer.json, CPU);
4) сверяет строки конфига с логом (config_problems из lc-runner, ТЗ §5.2);
5) пишет verify.json; сервер гасит.

xhigh считается применённым, если reasoning(xhigh) > reasoning(high)
(хотя бы заметно) — при равенстве фиксируется несоответствие;
off — если reasoning(off) заметно меньше reasoning(high).
"""
import argparse
import importlib.util
import json
import os
import signal
import subprocess
import time
import urllib.request

from tokenizers import Tokenizer

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lcr", os.path.join(HERE, "lc-runner.py"))
lcr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lcr)
TOK = Tokenizer.from_file("/mnt/models-store/Qwen4-35B-A3B/tokenizer/tokenizer.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="qf-final")
    ap.add_argument("--engines", default="/root/qefinal/engines.json")
    ap.add_argument("--prompt", default="/root/qefinal/prompts-32K/lc01-multi-needle-r0.txt")
    ap.add_argument("--out", default="/root/qefinal/verify.json")
    ap.add_argument("--log", default="/root/qefinal/logs-verify-server.log")
    args = ap.parse_args()
    cfg = {e["id"]: e for e in json.load(open(args.engines))["engines"]}[args.engine]
    base = "http://127.0.0.1:%s/v1" % cfg["port"]

    if os.path.dirname(args.log):
        os.makedirs(os.path.dirname(args.log), exist_ok=True)
    logf = open(args.log, "w")
    proc = subprocess.Popen(["bash", "-c", cfg["start"]], stdout=logf,
                            stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    out = {"engine": args.engine, "start_cmd": cfg["start"], "notes": []}
    try:
        t0 = time.time()
        model_id = None
        while time.time() - t0 < 900:
            try:
                d = lcr.http_json(base + "/models", timeout=5)
                if d.get("data"):
                    model_id = d["data"][0]["id"]
                    break
            except Exception:
                pass
            if proc.poll() is not None:
                out["notes"].append("server died at startup rc=%s" % proc.returncode)
                break
            time.sleep(2)
        if not model_id:
            out["status"] = "failed_startup"
            json.dump(out, open(args.out, "w"), ensure_ascii=False, indent=1)
            return
        out["model_id"] = model_id
        content = open(args.prompt, encoding="utf-8").read()
        res = {}
        for eff in ("off", "high", "xhigh"):
            try:
                p = lcr.build_payload(cfg, model_id, content, 1024)
                p["reasoning_effort"] = eff
                sr = lcr.stream_chat(base, p, "", 1200)
                usage = sr.usage or {}
                comp = usage.get("completion_tokens")
                vis = len(TOK.encode(sr.content or "", add_special_tokens=False).ids)
                res[eff] = {"completion_tokens": comp, "visible_tokens": vis,
                            "reasoning_tokens_est": (comp - vis) if comp else None,
                            "reasoning_chars": len(sr.reasoning or ""),
                            "finish": sr.finish_reason,
                            "prompt_tokens": usage.get("prompt_tokens")}
            except Exception as e:   # 1.7.3 отвечает 400 на off (исправлено в 1.7.4)
                res[eff] = {"error": ("%s: %s" % (type(e).__name__, e))[:160]}
            time.sleep(3)
        out["ab"] = res
        rh = res.get("high", {}).get("reasoning_tokens_est")
        rx = res.get("xhigh", {}).get("reasoning_tokens_est")
        ro = res.get("off", {}).get("reasoning_tokens_est")
        if rx is None or rh is None:
            out["xhigh_applied"] = None
        else:
            out["xhigh_applied"] = (rx or 0) > (rh or 0)
        if "error" in res.get("off", {}):
            out["off_applied"] = False   # уровень не поддерживается (1.7.3: 400)
        elif ro is None or rh is None:
            out["off_applied"] = None
        else:
            out["off_applied"] = (ro or 0) < (rh or 0)
        time.sleep(2)
        with open(args.log, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        evi = [ln[:300] for ln in lines
               if any(k in ln.lower() for k in
                      ("context:", "kv", "reasoning effort probe", "vision",
                       "drafter", "accept", "env:", "flash_", "4-bit"))][:30]
        out["startup_evidence"] = evi
        out["config_check"] = lcr.config_problems(evi, cfg)
        out["status"] = "ok"
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            pass
        time.sleep(4)
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
        logf.close()
    json.dump(out, open(args.out, "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: out.get(k) for k in
                      ("status", "xhigh_applied", "off_applied",
                       "config_check")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
