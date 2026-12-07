#!/usr/bin/env python3
# bench-qe.py — QEngine OpenAI-API benchmark: TTFT, prefill tok/s, decode tok/s, totals.
# Harness for task qwen38-qengine-3080x2-20261207 (CT128). stdlib only.
# Usage:
#   python3 bench-qe.py --url http://127.0.0.1:8080/v1 --model NAME \
#       --prompt-file P.txt --max-tokens 256 --tag baseline --out results.jsonl [--repeats 3]
# Greedy (temperature 0) by default for reproducible speed runs; quality runs use the model sampling.
import json, time, argparse, urllib.request

def one_call(url, model, prompt, max_tokens, temperature, timeout=3600):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    req = urllib.request.Request(url + "/chat/completions", data=json.dumps(payload).encode())
    req.add_header("Content-Type", "application/json")
    t0 = time.monotonic()
    ttft = None; t_last = None; t_end = None
    out_chars = 0; prompt_tokens = None; completion_tokens = None
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                t_end = time.monotonic(); break
            try:
                ch = json.loads(data)
            except Exception:
                continue
            if ch.get("usage"):
                u = ch["usage"]
                if u.get("prompt_tokens") is not None: prompt_tokens = u["prompt_tokens"]
                if u.get("completion_tokens") is not None: completion_tokens = u["completion_tokens"]
            for c in ch.get("choices", []):
                d = c.get("delta", {})
                if d.get("content"):
                    now = time.monotonic()
                    if ttft is None:
                        ttft = now
                    t_last = now
                    out_chars += len(d["content"])
    if t_end is None: t_end = time.monotonic()
    if ttft is None: ttft = t_end
    return {
        "ttft_s": ttft - t0,
        "decode_span_s": (t_last - ttft) if t_last else 0.0,
        "total_s": t_end - t0,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "out_chars": out_chars,
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--prompt-file", required=True)
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--tag", default="run")
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeats", type=int, default=1)
    args = ap.parse_args()
    prompt = open(args.prompt_file, encoding="utf-8").read()
    out = open(args.out, "a", encoding="utf-8")
    for i in range(args.repeats):
        r = one_call(args.url, args.model, prompt, args.max_tokens, args.temperature)
        pt = r["prompt_tokens"]; ct = r["completion_tokens"]
        prefill_tps = (pt / r["ttft_s"]) if (pt and r["ttft_s"] > 0) else None
        decode_tps = ((ct - 1) / r["decode_span_s"]) if (ct and ct > 1 and r["decode_span_s"] > 0) else None
        rec = {
            "tag": args.tag, "repeat": i, "model": args.model,
            "prompt_tokens": pt, "completion_tokens": ct,
            "ttft_s": round(r["ttft_s"], 4),
            "decode_span_s": round(r["decode_span_s"], 4),
            "total_s": round(r["total_s"], 4),
            "prefill_tok_s": round(prefill_tps, 2) if prefill_tps else None,
            "decode_tok_s": round(decode_tps, 2) if decode_tps else None,
            "out_chars": r["out_chars"],
        }
        out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()
        print(json.dumps(rec, ensure_ascii=False))
    out.close()

if __name__ == "__main__":
    main()