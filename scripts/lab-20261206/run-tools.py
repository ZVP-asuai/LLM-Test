#!/usr/bin/env python3
# run-tools.py — function-calling харнесс (ТЗ §6: один вызов, цепочка, обработка результата).
# Только stdlib. Для каждого задания: шлёт tools, ловит tool_calls, симулирует тул по таблице
# ответов, доигрывает диалог до финального текста и проверяет ожидание. JSONL-отчёт как у батареи.
# Запуск: python3 run-tools.py --url http://127.0.0.1:8081/v1 --model NAME --tasks tasks-fc.json --out fc.jsonl
import json, time, argparse, urllib.request

def post(url, payload, key=None, timeout=300):
    req = urllib.request.Request(url + "/chat/completions", data=json.dumps(payload).encode("utf-8"))
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))

def simulate(name, arguments, outputs):
    # аргументы тула — JSON-строка; ищем, какой ключ из таблицы встречается в них
    for k, v in outputs.get(name, {}).items():
        if k in (arguments or ""):
            return v
    return "нет данных"

def run_task(url, model, t, key):
    msgs = [{"role": "user", "content": t["user"]}]
    tools = t["tools"]
    pending = list(t.get("expect_calls", []))
    seen, detail = [], []
    t0 = time.monotonic()
    final = ""
    for rnd in range(t.get("max_rounds", 3)):
        r = post(url, {"model": model, "messages": msgs, "tools": tools, "temperature": 0}, key)
        ch = r["choices"][0]["message"]
        calls = ch.get("tool_calls") or []
        if not calls:
            final = ch.get("content") or ""
            break
        msgs.append({"role": "assistant", "content": ch.get("content") or "", "tool_calls": calls})
        for c in calls:
            fn = c["function"]["name"]
            args = c["function"].get("arguments", "")
            seen.append(fn)
            for e in list(pending):
                if e["name"] == fn and e.get("arg_contains", "") in args:
                    pending.remove(e)
            out = simulate(fn, args, t.get("tool_outputs", {}))
            detail.append(f"{fn}({args[:80]}) -> {out[:60]}")
            msgs.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
    else:
        detail.append("max_rounds_exceeded")
    verdict = "pass" if (not pending and all(s in final for s in t.get("final_must_contain", []))) else "fail"
    if verdict == "fail" and pending:
        verdict = "fail:no-call:" + ",".join(e["name"] for e in pending)
    elif verdict == "fail":
        verdict = "fail:final"
    return {"task": t["id"], "verdict": verdict, "calls_seen": seen,
            "total_s": round(time.monotonic() - t0, 2), "detail": "; ".join(detail)[:400],
            "final_head": final[:200]}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1")
    ap.add_argument("--key", default="")
    ap.add_argument("--model", required=True)
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    tasks = json.load(open(args.tasks, encoding="utf-8"))
    with open(args.out, "w", encoding="utf-8") as out:
        for t in tasks:
            try:
                rec = run_task(args.url, args.model, t, args.key or None)
            except Exception as e:
                rec = {"task": t["id"], "verdict": "error", "detail": str(e)[:200]}
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            print(f"{t['id']}: {rec['verdict']} {rec.get('detail','')[:100]}")

if __name__ == "__main__":
    main()
