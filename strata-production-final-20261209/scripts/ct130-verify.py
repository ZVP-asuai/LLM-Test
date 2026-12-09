#!/usr/bin/env python3
# ct130-verify.py — контрольные запросы к production-службе Strata в CT130 (запускается встроенным Python комплекта
# Control: python3.12 -I ct130-verify.py ...). Проверяет: /health; защиту ключом (без ключа и с неверным ключом ответ
# не 200); короткий запрос (17 × 23 = 391); запрос с промптом около 8000 токенов и заметкой в середине (код и число
# должны быть в видимом ответе); после каждого запроса — /health и память обеих карт. Значение ключа не печатается и в
# файлы не пишется. Только стандартная библиотека.
import argparse, json, os, re, subprocess, sys, time, urllib.error, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8080)
ap.add_argument("--key-file", default=None)
ap.add_argument("--doc", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--only", choices=["all", "short"], default="short")   # short — только /health и короткий запрос
ap.add_argument("--target-tokens", type=int, default=8000)
a = ap.parse_args()

key = None
if a.key_file:                      # значение ключа не печатается и в файлы не пишется
    for ln in open(a.key_file, encoding="utf-8"):
        if ln.startswith("STRATA_API_KEY="):
            key = ln.split("=", 1)[1].strip().strip('"').strip("'")
os.makedirs(a.out, exist_ok=True)
res = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "only": a.only}
fails = []


def http(path, body=None, k=None, timeout=60):
    hdr = {"Content-Type": "application/json"}
    if k:
        hdr["Authorization"] = "Bearer " + k
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (a.port, path), data=json.dumps(body).encode() if body is not None else None, headers=hdr)
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), round(time.time() - t, 3)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300], round(time.time() - t, 3)
    except Exception as e:  # noqa: BLE001 — любая ошибка транспорта фиксируется как отказ
        return 0, "ERR %s" % e, round(time.time() - t, 3)


def health():
    c, b, _ = http("/health", k=key)
    try:
        j = json.loads(b)
    except ValueError:
        j = {}
    return c, j


def gpus():
    out = subprocess.run(["nvidia-smi", "--query-gpu=index,memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
    return [int(x.split(",")[1]) for x in out.strip().splitlines() if "," in x]


def chat(content, max_tokens, budget):
    body = {"model": "qwen3.8", "messages": [{"role": "user", "content": content}], "temperature": 0.0,
            "max_tokens": max_tokens, "stream": False, "reasoning_budget_tokens": budget}
    c, b, dt = http("/v1/chat/completions", body, key, timeout=900)
    try:
        j = json.loads(b)
    except ValueError:
        return {"code": c, "time_s": dt, "error": b[:300]}
    m = (j.get("choices") or [{}])[0]
    return {"code": c, "time_s": dt, "finish": m.get("finish_reason"), "content": m.get("message", {}).get("content") or "",
            "usage": j.get("usage"), "error": (j.get("error") or {}).get("message") if isinstance(j.get("error"), dict) else None}


def after(tag):
    c, h = health()
    g = gpus()
    ok = c == 200 and h.get("loaded") is True and len(g) >= 2 and min(g) >= 15000
    res[tag] = {"health_code": c, "loaded": h.get("loaded"), "vram_mib": g, "ok": ok}
    if not ok:
        fails.append("%s: модель выгружена или память карт мала после запроса" % tag)
    return ok


c, h = health()
res["health"] = h
print("HEALTH code=%s loaded=%s max_context=%s images=%s api_key=%s model=%s" % (c, h.get("loaded"), h.get("max_context"), h.get("images"), h.get("api_key"), h.get("model")))
if not (c == 200 and h.get("loaded") is True and h.get("max_context") == 262144):
    fails.append("/health: служба не готова или модель не загружена")
if key is None:
    if h.get("api_key") is True:
        fails.append("служба требует ключ, а --key-file не задан")
    print("KEY    не задан (--key-file): проверка защиты ключом пропущена")
else:
    c1, _, _ = http("/v1/models")
    c2, _, _ = http("/v1/models", k="wrong-key-" + "0" * 16)
    c3, _, _ = http("/v1/models", k=key)
    res["key"] = {"no_key": c1, "wrong_key": c2, "right_key": c3}
    key_ok = c1 != 200 and c2 != 200 and c3 == 200
    print("KEY    без ключа -> %s; с неверным ключом -> %s; с верным -> %s" % (c1, c2, c3))
    if not key_ok:
        fails.append("защита ключом: без ключа %s, с неверным ключом %s, с верным %s (нужно: не 200, не 200, 200)" % (c1, c2, c3))

r = chat("Вычисли 17 × 23. Ответь только числом, без пояснений.", 256, 128)
digits = re.sub(r"\D", "", r.get("content", ""))
r["ok"] = r.get("code") == 200 and r.get("finish") == "stop" and digits == "391" and not r.get("error")
res["short"] = {k2: v for k2, v in r.items() if k2 != "content"} | {"answer": r.get("content", "")[:200]}
print("SHORT  code=%s finish=%s time=%ss answer=%r usage=%s => %s" % (r.get("code"), r.get("finish"), r.get("time_s"), r.get("content", "")[:60], r.get("usage"), "OK" if r["ok"] else "FAIL"))
if not r["ok"]:
    fails.append("короткий запрос: ответ не 391 или ошибка %s" % r.get("error"))
after("after_short")

if a.only == "all":
    doc = open(a.doc, encoding="utf-8").read()
    # та же калибровка счётчика токенов движка, что в лаборатории: tokens(frac) = 260434.5 * frac + 872.1
    frac = (a.target_tokens - 872.1) / 260434.5
    n = int(len(doc) * frac)
    half = n // 2
    note = "\n[ЗАМЕТКА-1] Служебная контрольная запись CT130-8K, пункт 1. Кодовое слово: KTRV-4821-ZP. Числовое значение: 4821. Конец записи.\n"
    q = ("\n\nНайди в тексте выше служебную контрольную запись и выведи в ответе ТОЛЬКО две строки:\n"
         "КОД=<кодовое слово>\nЗНАЧЕНИЕ=<числовое значение>\nНичего не добавляй до, между и после этих строк.")
    r = chat("nonce-8k-%d\n" % time.time_ns() + doc[:half] + note + doc[half:n] + q, 512, 256)
    txt = re.sub(r"[^A-Z0-9]", "", (r.get("content") or "").upper())
    pt = (r.get("usage") or {}).get("prompt_tokens")
    r["ok"] = r.get("code") == 200 and r.get("finish") == "stop" and "KTRV4821ZP" in txt and "4821" in txt and not r.get("error") and bool(pt and 7000 <= pt <= 9000)
    res["k8"] = {k2: v for k2, v in r.items() if k2 != "content"} | {"answer": r.get("content", "")[:300], "prompt_tokens": pt}
    print("K8     code=%s finish=%s time=%ss prompt_tokens=%s answer=%r => %s" % (r.get("code"), r.get("finish"), r.get("time_s"), pt, r.get("content", "")[:80], "OK" if r["ok"] else "FAIL"))
    if not r["ok"]:
        fails.append("запрос 8000 токенов: заметка не найдена в видимом ответе или ошибка %s" % r.get("error"))
    after("after_k8")

res["fails"] = fails
res["verdict"] = "PASS" if not fails else "FAIL"
json.dump(res, open(os.path.join(a.out, "verify-api-%s.json" % a.only), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("VERIFY-API health=%s key=%s short=%s k8=%s => %s%s" % (
    res["health"].get("loaded"), "-" if key is None else "ok" if key_ok else "FAIL", res["short"]["ok"],
    res.get("k8", {}).get("ok", "-"), res["verdict"], "" if not fails else " (" + "; ".join(fails) + ")"))
sys.exit(0 if not fails else 1)
