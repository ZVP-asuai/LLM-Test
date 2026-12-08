#!/usr/bin/env python3
# quality-battery: 6 text prompts + Vision (PIL) + Function Calling. stdlib+PIL.
import json, time, base64, io, os, sys, urllib.request
API = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"
OUT = "/root/strata-phase2-20261208"
os.makedirs(OUT + "/answers", exist_ok=True)
PROMPTS = ["q_ru_grammar", "q_reason_logic", "q_reason_math", "q_code_python", "q_code_debug", "q_tech_kv"]

def post(body, timeout=600):
    req = urllib.request.Request(API + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)

def stream_probe(tag, messages, max_tokens=1024):
    body = {"model": "qwen3.8", "messages": messages, "max_tokens": max_tokens,
            "temperature": 0.0, "stream": True, "stream_options": {"include_usage": True}}
    t0 = time.time(); first = None; first_vis = None; finish = None; usage = None
    content = []; reasoning = []
    with post(body) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"): continue
            d = line[5:].strip()
            if d == "[DONE]": break
            try: ch = json.loads(d)
            except Exception: continue
            if ch.get("usage"): usage = ch["usage"]
            for c in ch.get("choices", []):
                dl = c.get("delta") or {}
                cc = dl.get("content"); rc = dl.get("reasoning_content") or dl.get("reasoning")
                if cc:
                    now = time.time()
                    if first is None: first = now
                    if first_vis is None: first_vis = now
                    content.append(cc)
                if rc:
                    now = time.time()
                    if first is None: first = now
                    reasoning.append(rc)
                if c.get("finish_reason"): finish = c["finish_reason"]
    total = time.time() - t0
    text = "".join(content)
    rec = {"tag": tag, "prompt_tokens": (usage or {}).get("prompt_tokens"),
           "completion_tokens": (usage or {}).get("completion_tokens"),
           "ttft_s": round(first - t0, 3) if first else None,
           "first_visible_s": round(first_vis - t0, 3) if first_vis else None,
           "total_s": round(total, 3), "finish_reason": finish,
           "visible_chars": len(text), "reasoning_chars": len("".join(reasoning)),
           "decode_tok_s": round((usage or {}).get("completion_tokens", 0) / max(total - (first - t0 if first else total), 0.001), 1)}
    with open(f"{OUT}/answers/{tag}.txt", "w", encoding="utf-8") as f:
        f.write("=== VISIBLE ===\n" + text + "\n\n=== REASONING ===\n" + "".join(reasoning))
    return rec

def main():
    recs = []
    for tag in PROMPTS:
        prompt = open(f"/root/q-strata/{tag}.txt", encoding="utf-8").read()
        try:
            rec = stream_probe(tag, [{"role": "user", "content": prompt}])
        except Exception as e:
            rec = {"tag": tag, "error": str(e)[:200]}
        recs.append(rec); print(json.dumps(rec, ensure_ascii=False), flush=True)
    # Vision: red circle left + blue square right (as yesterday's battery)
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (512, 512), "white")
        dr = ImageDraw.Draw(img)
        dr.ellipse([60, 180, 220, 340], fill="red")
        dr.rectangle([300, 180, 460, 340], fill="blue")
        buf = io.BytesIO(); img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode()
        msg = [{"role": "user", "content": [
            {"type": "text", "text": "Опиши, какие фигуры и какого цвета расположены на этой картинке и где (слева/справа)."},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}]
        rec = stream_probe("q_vision", msg, max_tokens=512)
    except Exception as e:
        rec = {"tag": "q_vision", "error": str(e)[:200]}
    recs.append(rec); print(json.dumps(rec, ensure_ascii=False), flush=True)
    # Function calling (non-stream)
    try:
        body = {"model": "qwen3.8", "messages": [{"role": "user", "content": "Какая погода в Москве? Use the tool."}],
                "tools": [{"type": "function", "function": {"name": "get_weather",
                    "description": "Get current weather for a city",
                    "parameters": {"type": "object", "properties": {"city": {"type": "string"}, "units": {"type": "string", "enum": ["celsius", "fahrenheit"]}}, "required": ["city"]}}}],
                "temperature": 0.0, "max_tokens": 256}
        t0 = time.time()
        with post(body) as r:
            resp = json.loads(r.read().decode("utf-8", "replace"))
        msg = resp.get("choices", [{}])[0].get("message", {})
        tc = msg.get("tool_calls")
        rec = {"tag": "q_fc", "tool_calls": tc, "content": (msg.get("content") or "")[:300],
               "total_s": round(time.time() - t0, 3), "finish_reason": resp.get("choices", [{}])[0].get("finish_reason")}
    except Exception as e:
        rec = {"tag": "q_fc", "error": str(e)[:300]}
    recs.append(rec); print(json.dumps(rec, ensure_ascii=False), flush=True)
    with open(f"{OUT}/quality.jsonl", "w", encoding="utf-8") as f:
        for r in recs: f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("QUALITY_DONE", flush=True)

main()
