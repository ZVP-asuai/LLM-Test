#!/usr/bin/env python3
# run-battery.py — единая батарея качества+скорости CT128 (2026-12-06).
# Только stdlib. Отправляет задания tasks.json в OpenAI-совместимый API (stream),
# пишет JSONL с TTFT/prefill/decode/полным временем/токенами/хэшем ответа/вердиктом.
# Запуск: python3 run-battery.py --url http://127.0.0.1:8080/v1 --model NAME \
#         --tasks tasks.json --out results.jsonl [--only id,id] [--repeat 1] [--no-reasoning]
import json, time, sys, re, base64, argparse, urllib.request, hashlib

def http_post(url, payload, key=None, timeout=1800):
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"))
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))

def stream_chat(url, payload, key=None, timeout=3600):
    req = urllib.request.Request(url + "/chat/completions", data=json.dumps(payload).encode("utf-8"))
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    t0 = time.monotonic()
    ttft = None          # TTFT движка: первый токен в принципе (может быть reasoning)
    ttft_text = None     # TTFT первого ВИДИМОГО текста (content-токен) — отдельная метрика
    answer = []
    reasoning_chars = 0
    usage = {}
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
                rc = d.get("reasoning_content") or d.get("reasoning")
                if rc:
                    if ttft is None:
                        ttft = time.monotonic() - t0
                    reasoning_chars += len(rc)
                if d.get("content"):
                    now = time.monotonic() - t0
                    if ttft is None:
                        ttft = now
                    if ttft_text is None:
                        ttft_text = now
                    answer.append(d["content"])
    total = time.monotonic() - t0
    return "".join(answer), reasoning_chars, ttft or total, ttft_text, total, usage

def render_prompt(p, base_dir):
    if isinstance(p, str) and p.startswith("@file:"):
        with open(base_dir + "/" + p[6:], encoding="utf-8") as f:
            return f.read()
    return p

def img_dataurl(path):
    with open(path, "rb") as f:
        b = f.read()
    ext = path.rsplit(".", 1)[-1].lower()
    mime = "image/png" if ext == "png" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(b).decode()

def check(task, text):
    c = task.get("check", {})
    low = text.lower()
    if not c:
        return None
    for kw in c.get("must_contain", []):
        if kw.lower() not in low:
            return "fail:must:" + kw
    for kw in c.get("must_not", []):
        if kw.lower() in low:
            return "fail:not:" + kw
    if "word_max" in c:
        n = len(text.split())
        if n > c["word_max"]:
            return f"fail:words:{n}>{c['word_max']}"
    if "min_len" in c and len(text.strip()) < c["min_len"]:
        return "fail:len"
    return "pass"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1")
    ap.add_argument("--key", default="")
    ap.add_argument("--model", required=True)
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--no-reasoning", action="store_true")
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--run-id", default="", help="идентичник прогона; пишется в каждую запись и в <out>.run.json")
    ap.add_argument("--meta", default="", help="путь к run.json; по умолчанию <out>.run.json")
    ap.add_argument("--append", action="store_true", help="дописывать в --out вместо перезаписи (иначе был бап: старт поверх старого файла)")
    ap.add_argument("--off-as", default="", help="чем заменять reasoning_effort=off (QEngine: none; пусто — слать off как есть)")
    args = ap.parse_args()
    base = args.tasks.rsplit("/", 1)[0] if "/" in args.tasks else "."
    only = set(x for x in args.only.split(",") if x)
    tasks = json.load(open(args.tasks, encoding="utf-8"))
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    out = open(args.out, "a" if args.append else "w", encoding="utf-8")
    for task in tasks:
        if only and task["id"] not in only:
            continue
        for rep in range(args.repeat):
            user = render_prompt(task["prompt"], base)
            if task.get("image"):
                content = [{"type": "text", "text": user},
                           {"type": "image_url", "image_url": {"url": img_dataurl(base + "/" + task["image"])}}]
            else:
                content = user
            payload = {
                "model": args.model,
                "messages": [{"role": "user", "content": content}],
                "max_tokens": task.get("max_tokens", 800),
                "temperature": args.temperature, "top_p": args.top_p, "top_k": args.top_k,
                "stream": True,
                "stream_options": {"include_usage": True},
            }
            if not args.no_reasoning and task.get("reasoning"):
                rv = task["reasoning"]
                if rv == "off" and args.off_as:
                    rv = args.off_as
                payload["reasoning_effort"] = rv
            try:
                ans, rchars, ttft, ttft_text, total, usage = stream_chat(args.url, payload, args.key or None)
            except Exception as e:
                ans, rchars, ttft, ttft_text, total, usage = f"ERROR: {e}", 0, 0, None, 0, {}
            pt = usage.get("prompt_tokens")
            ct = usage.get("completion_tokens")
            # decode считаем от первого ВИДИМОГО токена контента, а не от reasoning-токена
            dec_base = (total - (ttft_text if ttft_text is not None else ttft))
            rec = {
                "run_id": args.run_id,
                "task": task["id"], "rep": rep, "engine": task.get("engine", "any"),
                "ttft_s": round(ttft, 3),
                "ttft_text_s": round(ttft_text, 3) if ttft_text is not None else None,
                "total_s": round(total, 3),
                "prompt_tokens": pt, "completion_tokens": ct,
                "prefill_tps": round(pt / ttft, 1) if pt and ttft > 0 else None,
                "decode_tps": round(ct / dec_base, 1) if ct and dec_base > 0.05 else None,
                "reasoning_chars": rchars,
                "answer_sha": hashlib.sha256(ans.encode("utf-8")).hexdigest()[:16],
                "answer_head": ans[:300],
                "verdict": check(task, ans),
            }
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            print(f"{task['id']} rep{rep}: ttft={rec['ttft_s']}s total={rec['total_s']}s "
                  f"dec={rec['decode_tps']} verdict={rec['verdict']}")
            if ans.startswith("ERROR:"):
                print("  " + ans[:200])
    out.close()
    # run.json — паспорт прогона (ТЗ §9): модель, движок, sampling, контекст, дата, N записей
    meta_path = args.meta or (args.out + ".run.json")
    nrec = sum(1 for _ in open(args.out, encoding="utf-8"))
    meta = {
        "run_id": args.run_id, "started": started, "endpoint": args.url, "model": args.model,
        "tasks_file": args.tasks, "only": sorted(only) if only else "all",
        "sampling": {"temperature": args.temperature, "top_p": args.top_p, "top_k": args.top_k,
                     "reasoning": ("disabled" if args.no_reasoning else "per-task")},
        "records": nrec, "out": args.out,
    }
    with open(meta_path, "w", encoding="utf-8") as mf:
        json.dump(meta, mf, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
