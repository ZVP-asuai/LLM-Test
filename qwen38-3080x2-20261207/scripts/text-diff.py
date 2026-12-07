#!/usr/bin/env python3
"""text-diff.py — greedy output comparison of two QEngine servers (or same server, two ngram formats).

Sends the same prompt (temp 0, max_tokens) to both URLs, collects reasoning_content+content,
reports exact-match / near-match (edit-distance ratio) and the first divergence position.
Usage: python3 text-diff.py URL_A URL_B PROMPT_FILE [MAXTOK] [TAG_A] [TAG_B]
"""
import json, sys, urllib.request

def gen(url, model, prompt, maxtok):
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
               "temperature": 0.0, "max_tokens": maxtok, "stream": False}
    req = urllib.request.Request(url + "/chat/completions", data=json.dumps(payload).encode())
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=600) as r:
        ch = json.load(r)
    m = ch["choices"][0]["message"]
    return (m.get("reasoning_content") or "") + (m.get("content") or ""), ch.get("usage", {})

def main():
    url_a, url_b, pf = sys.argv[1], sys.argv[2], sys.argv[3]
    maxtok = int(sys.argv[4]) if len(sys.argv) > 4 else 128
    ta = sys.argv[5] if len(sys.argv) > 5 else "A"
    tb = sys.argv[6] if len(sys.argv) > 6 else "B"
    model = "qwen3.8-flash-next-qengine"
    prompt = open(pf, encoding="utf-8").read()
    text_a, ua = gen(url_a, model, prompt, maxtok)
    text_b, ub = gen(url_b, model, prompt, maxtok)
    print(f"{ta}: {len(text_a)} chars, completion_tokens={ua.get('completion_tokens')}")
    print(f"{tb}: {len(text_b)} chars, completion_tokens={ub.get('completion_tokens')}")
    if text_a == text_b:
        print("RESULT: EXACT MATCH")
        return
    # first divergence
    n = min(len(text_a), len(text_b))
    i = 0
    while i < n and text_a[i] == text_b[i]:
        i += 1
    same_len_ratio = 1.0 - abs(len(text_a) - len(text_b)) / max(len(text_a), len(text_b), 1)
    print(f"RESULT: DIFFER — first divergence at char {i}/{n} (len ratio {same_len_ratio:.3f})")
    print(f"  A[{max(0,i-40)}:{i+40}]: {text_a[max(0,i-40):i+40]!r}")
    print(f"  B[{max(0,i-40)}:{i+40}]: {text_b[max(0,i-40):i+40]!r}")

if __name__ == "__main__":
    main()