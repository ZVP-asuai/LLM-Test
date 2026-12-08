#!/usr/bin/env python3
"""final-probe.py — streaming OpenAI-compatible probe (stdlib only).
usage:
  final-probe.py single <tag> <prompt_file> <max_tokens> <out_jsonl> [api] [model]
  final-probe.py par2   <tag> <prompt_file> <max_tokens> <out_jsonl> [api] [model]
  final-probe.py save   <tag> <prompt_file> <max_tokens> <out_text> [api] [model]
Records: ttft_s (first token), first_visible_s (first non-reasoning content),
total_s, prompt_tokens, completion_tokens, prefill_tok_s, decode_tok_s, finish_reason.
"""
import json, sys, time, threading, urllib.request

def _post(api, body, timeout=1800):
    req = urllib.request.Request(api + "/v1/chat/completions",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)

def _stream(api, model, prompt, max_tokens, res, idx, save_path=None):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "temperature": 0.0, "stream": True,
            "stream_options": {"include_usage": True}}
    t0 = time.time(); first = None; first_vis = None
    usage = None; finish = None; cc = 0; rc = 0
    text_parts = []
    try:
        with _post(api, body) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                d = line[5:].strip()
                if d == "[DONE]":
                    break
                try:
                    ch = json.loads(d)
                except Exception:
                    continue
                if ch.get("usage"):
                    usage = ch["usage"]
                for c in ch.get("choices", []):
                    dl = c.get("delta") or {}
                    cont = dl.get("content")
                    if cont:
                        now = time.time()
                        if first is None: first = now
                        first_vis = now
                        cc += len(cont)
                        text_parts.append(cont)
                    rsn = dl.get("reasoning_content") or dl.get("reasoning")
                    if rsn:
                        if first is None: first = time.time()
                        rc += len(rsn)
                    if c.get("finish_reason"): finish = c["finish_reason"]
    except Exception as e:
        res[idx] = {"error": repr(e)}
        return
    t1 = time.time()
    pt = (usage or {}).get("prompt_tokens")
    ctok = (usage or {}).get("completion_tokens")
    span = (t1 - first) if first else None
    rec = {
        "ttft_s": round(first - t0, 4) if first else None,
        "first_visible_s": round(first_vis - t0, 4) if first_vis else None,
        "total_s": round(t1 - t0, 4),
        "prompt_tokens": pt, "completion_tokens": ctok,
        "prefill_tok_s": round(pt / (first - t0), 1) if pt and first else None,
        "decode_tok_s": round(ctok / span, 1) if ctok and span and span > 0.01 else None,
        "finish_reason": finish, "content_chars": cc, "reasoning_chars": rc,
    }
    if save_path:
        with open(save_path, "w", encoding="utf-8") as f:
            f.write("".join(text_parts))
    res[idx] = rec

def _model_name(api, model):
    if model:
        return model
    try:
        with urllib.request.urlopen(api + "/v1/models", timeout=10) as r:
            j = json.load(r)
        return j["data"][0]["id"]
    except Exception:
        return "qwen3.8-flash-next-qengine"

def main():
    mode = sys.argv[1]
    tag, pfile, mt, out = sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
    api = sys.argv[6] if len(sys.argv) > 6 else "http://127.0.0.1:8080"
    model = _model_name(api, sys.argv[7] if len(sys.argv) > 7 else None)
    prompt = open(pfile, encoding="utf-8", errors="replace").read()

    if mode == "save":
        res = {}
        _stream(api, model, prompt, mt, res, 0, save_path=out)
        res[0].update({"tag": tag, "model": model, "prompt_file": pfile})
        print(json.dumps(res[0], ensure_ascii=False))
        return

    if mode == "par2":
        res = {}
        th = [threading.Thread(target=_stream, args=(api, model, prompt, mt, res, i)) for i in range(2)]
        t0 = time.time()
        for t in th: t.start()
        for t in th: t.join()
        wall = time.time() - t0
        recs = []
        for i in range(2):
            r = res.get(i, {"error": "missing"}); r.update({"tag": tag, "model": model, "slot": i})
            recs.append(r)
        agg = {"tag": tag + "-par2", "model": model, "wall_s": round(wall, 3),
               "aggregate_decode_tok_s": round(sum((r.get("decode_tok_s") or 0) for r in recs), 1),
               "aggregate_prefill_tok_s": round(sum((r.get("prefill_tok_s") or 0) for r in recs), 1),
               "records": recs}
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(agg, ensure_ascii=False) + "\n")
        print(json.dumps(agg, ensure_ascii=False))
        return

    # single
    res = {}
    _stream(api, model, prompt, mt, res, 0)
    rec = res.get(0, {"error": "missing"})
    rec.update({"tag": tag, "model": model, "prompt_file": pfile, "ts": int(time.time())})
    with open(out, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False))

if __name__ == "__main__":
    main()