#!/usr/bin/env python3
# run-ladder.py — лестница контекста 8K→512K по longdocs с иглами (make-long.py).
# Для каждого размера: холодный запрос (впервые) и тёплый (повтор сразу, проверка
# prompt-cache/reuse). Проверяетrecall всех трёх игл, пишет TTFT/total/prefill, VRAM/RAM.
# Только stdlib. Запуск: python3 run-ladder.py --url http://127.0.0.1:8082/v1 \
#   --model NAME --docs /root/lab-20261206/longdocs --out ladder.jsonl [--sizes 8k,32k,...] \
#   [--pgrep llama-server]
import json, time, subprocess, argparse, urllib.request

def stream_chat(url, payload, timeout=3600):
    req = urllib.request.Request(url + "/chat/completions", data=json.dumps(payload).encode("utf-8"))
    req.add_header("Content-Type", "application/json")
    t0 = time.monotonic(); ttft = None; answer = []; usage = {}
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                ch = json.loads(data)
            except Exception:
                continue
            if ch.get("usage"):
                usage = ch["usage"]
            for c in ch.get("choices", []):
                d = c.get("delta", {})
                if d.get("content"):
                    if ttft is None:
                        ttft = time.monotonic() - t0
                    answer.append(d["content"])
    return "".join(answer), ttft or (time.monotonic() - t0), time.monotonic() - t0, usage

def vram_mib():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(out.strip().splitlines()[0])
    except Exception:
        return None

def server_ram_mib(pgrep):
    if not pgrep:
        return None
    try:
        out = subprocess.run(["bash", "-c",
            "p=$(pgrep -f '%s' | head -1); awk '/VmRSS/{print int($2/1024)}' /proc/$p/status" % pgrep],
            capture_output=True, text=True, timeout=10).stdout
        return int(out.strip()) if out.strip() else None
    except Exception:
        return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--docs", default="/root/lab-20261206/longdocs")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sizes", default="8k,32k,64k,128k,256k,384k,512k")
    ap.add_argument("--pgrep", default="")
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--append", action="store_true")
    args = ap.parse_args()
    needles = ["ЛИСА", "МЕДЬ", "ОРБИТА"]
    out = open(args.out, "a" if args.append else "w", encoding="utf-8")
    for size in args.sizes.split(","):
        prompt = open(f"{args.docs}/fill_{size}.txt", encoding="utf-8").read()
        base = {"size": size, "model": args.model, "url": args.url}
        for pass_name in ("cold", "warm"):
            payload = {"model": args.model, "messages": [{"role": "user", "content": prompt}],
                       "max_tokens": args.max_tokens, "temperature": args.temperature,
                       "stream": True, "stream_options": {"include_usage": True}}
            try:
                ans, ttft, total, usage = stream_chat(args.url, payload)
                err = ""
            except Exception as e:
                ans, ttft, total, usage, err = f"ERROR: {e}", 0, 0, {}, str(e)[:160]
            low = ans.upper()
            pt = usage.get("prompt_tokens")
            rec = {**base, "pass": pass_name, "ttft_s": round(ttft, 3), "total_s": round(total, 3),
                   "prompt_tokens": pt,
                   "completion_tokens": usage.get("completion_tokens"),
                   "prefill_tps": round(pt / ttft, 1) if pt and ttft > 0 else None,
                   "needles_found": sum(1 for n in needles if n in low),
                   "verdict": "pass" if all(n in low for n in needles) and not err else ("error" if err else "fail:needle"),
                   "answer_head": ans[:120], "vram_mib": vram_mib(), "server_rss_mib": server_ram_mib(args.pgrep)}
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            print(f"{size:>4} {pass_name}: ttft={rec['ttft_s']}s total={rec['total_s']}s "
                  f"needles={rec['needles_found']}/3 verdict={rec['verdict']} vram={rec['vram_mib']}MiB")
    out.close()

if __name__ == "__main__":
    main()
