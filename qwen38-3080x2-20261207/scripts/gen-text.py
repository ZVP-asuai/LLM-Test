#!/usr/bin/env python3
"""gen-text.py — greedy generations from ONE QEngine server, saved to files for offline diff.

Two servers cannot run simultaneously on the 2x3080 (VRAM), so the A/B (int8 vs q6 ngram)
is sequential: gen texts from server A, swap, gen from server B, diff offline.

Usage: python3 gen-text.py URL OUTDIR PROMPT_FILE... [--maxtok N]
Writes OUTDIR/<promptbasename>.txt per prompt (reasoning_content + content, greedy temp 0).
"""
import json, os, sys, urllib.request

def main():
    args = sys.argv[1:]
    maxtok = 256
    if "--maxtok" in args:
        i = args.index("--maxtok"); maxtok = int(args[i + 1]); del args[i:i + 2]
    url, outdir = args[0], args[1]
    prompts = args[2:]
    os.makedirs(outdir, exist_ok=True)
    model = "qwen3.8-flash-next-qengine"
    for pf in prompts:
        prompt = open(pf, encoding="utf-8").read()
        payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
                   "temperature": 0.0, "max_tokens": maxtok, "stream": False}
        req = urllib.request.Request(url + "/chat/completions", data=json.dumps(payload).encode())
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=900) as r:
            ch = json.load(r)
        m = ch["choices"][0]["message"]
        text = (m.get("reasoning_content") or "") + (m.get("content") or "")
        out = os.path.join(outdir, os.path.basename(pf) + ".txt")
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"{pf} -> {out}: {len(text)} chars, completion_tokens={ch.get('usage', {}).get('completion_tokens')}")

if __name__ == "__main__":
    main()