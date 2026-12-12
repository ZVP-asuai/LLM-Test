#!/usr/bin/env bash
# tz3-fix.sh — ТЗ №3 дозаправка (GPU серийно):
# 1) офлайн-перескоринг АСУТП и funcall-text обоих квантов (ответы уже сохранены);
# 2) повтор funcall-native Q4_0 (один запрос, сервер llama ctrl);
# 3) TF-диалог cold/warm с исправленным dialog3.py (учёт reasoning-дельт).
set -uo pipefail
TZ3=/opt/ct128-lab/tz3; LAB=/opt/ct128-lab; LOG=$LAB/logs
RES=$TZ3/results-quality.jsonl
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && break; sleep 10; done

# --- 1: офлайн-перескоринг из сохранённых ответов ---
python3 -I - "$RES" "$TZ3" <<'PYR'
import json, sys, datetime
res, tz3 = sys.argv[1], sys.argv[2]
def asutp_score(path):
    ans = open(path, encoding="utf-8").read()
    cjk = len([c for c in ans if '\u4e00' <= c <= '\u9fff' or '\u3040' <= c <= '\u30ff'])
    terms = ["ПЛК", "PLC", "DI", "DO", "AI", "AO", "датчик", "клапан", "насос", "Modbus", "OPC"]
    found = [t for t in terms if t in ans]
    return {"pass": cjk == 0 and len(ans) > 1500 and len(found) >= 8, "cjk": cjk,
            "len": len(ans), "terms_found": f"{len(found)}/{len(terms)}", "note": "offline rescore"}
def fctext_score(path):
    ans = open(path, encoding="utf-8").read()
    ok, det = False, ""
    try:
        j = json.loads(ans[ans.index("{"): ans.rindex("}") + 1])
        ok = j.get("name") == "get_server_status" and isinstance(j.get("arguments"), dict) \
             and j["arguments"].get("host") == "db-master-03" and j["arguments"].get("verbose") is True
        det = json.dumps(j, ensure_ascii=False)[:200]
    except Exception as e:
        det = f"parse_fail: {e}"
    return {"pass": ok, "parsed": det, "note": "offline rescore"}
add = []
for q in ("q4k0", "q4km"):
    add.append((q, "ru-asutp", asutp_score(f"{tz3}/answers/quality_{q}_asutp.answer.txt")))
    add.append((q, "funcall-text", fctext_score(f"{tz3}/answers/quality_{q}_funcall-text.answer.txt")))
have = {(r.get("quant"), r.get("task")) for r in map(json.loads, open(res, encoding="utf-8"))}
with open(res, "a", encoding="utf-8") as f:
    for q, task, sc in add:
        if (q, task) in have:
            continue
        row = {"engine": "llamacpp", "quant": q, "cfg": "specmod", "task": task, "run": 1,
               "ok": bool(sc.get("pass")), "score": sc,
               "ts": datetime.datetime.now().isoformat(timespec="seconds")}
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"RESCORED {q}/{task}: pass={sc.get('pass')} {sc}")
PYR

# --- 2: funcall-native Q4_0 (повтор одного запроса) ---
LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-mod bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-fix.log" 2>&1 || { echo LLAMA_START_FAIL; }
python3 -I - "$TZ3" <<'PYF'
import json, sys, datetime, urllib.request
tz3 = sys.argv[1]
body = json.load(open("/tmp/tz3-fcn.json", encoding="utf-8"))
body.update({"stream": True, "stream_options": {"include_usage": True}, "cache_prompt": False})
req = urllib.request.Request("http://127.0.0.1:8081/v1/chat/completions", json.dumps(body).encode("utf-8"),
                             {"Content-Type": "application/json"})
tool = {}; usage = None
with urllib.request.urlopen(req, timeout=600) as r:
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        try: obj = json.loads(line[6:])
        except Exception: continue
        if isinstance(obj.get("usage"), dict): usage = obj["usage"]
        for ch in (obj.get("choices") or []):
            for t in (ch.get("delta") or {}).get("tool_calls") or []:
                i = t.get("index", 0)
                f = tool.setdefault(i, {"name": None, "arguments": ""})
                fn = t.get("function") or {}
                if fn.get("name"): f["name"] = fn["name"]
                if fn.get("arguments"): f["arguments"] += fn["arguments"]
f0 = tool.get(0, {})
try: args = json.loads(f0.get("arguments") or "{}")
except Exception: args = {}
ok = f0.get("name") == "get_server_status" and args.get("host") == "db-master-03" and args.get("verbose") is True
sc = {"pass": ok, "name": f0.get("name"), "arguments": args,
      "gen_n": (usage or {}).get("completion_tokens")}
res = tz3 + "/results-quality.jsonl"
have = any(r.get("task") == "funcall-native" and r.get("quant") == "q4k0"
           for r in map(json.loads, open(res, encoding="utf-8")))
if not have:
    with open(res, "a", encoding="utf-8") as f:
        f.write(json.dumps({"engine": "llamacpp", "quant": "q4k0", "cfg": "specmod",
                            "task": "funcall-native", "run": 1, "ok": ok, "score": sc,
                            "ts": datetime.datetime.now().isoformat(timespec="seconds")},
                           ensure_ascii=False) + "\n")
print("FUNCALL_NATIVE_Q4K0:", json.dumps(sc, ensure_ascii=False))
PYF
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4

# --- 3: TF-диалоги cold/warm (исправленный dialog3.py) ---
TF_ARGS="--prompt-cache-gib 8" bash $LAB/lab/start-tensorfold.sh 131072 > "$LOG/start-tz3-c-tf.log" 2>&1 || { echo TF_START_FAIL; exit 3; }
nohup bash $TZ3/mon3.sh "$(cat $LOG/tensorfold.pid)" 2 "$TZ3/thermal.csv" "cacheC-tf" >/dev/null 2>&1 < /dev/null &
MP3=$!
python3 -I "$TZ3/dialog3.py" http://127.0.0.1:8082/v1 true "$TZ3/answers/cache_tf_cold" "$TZ3/docs/answers-key-speed.json" NS32 > /tmp/tz3-c-tf1.json
python3 -I "$TZ3/dialog3.py" http://127.0.0.1:8082/v1 true "$TZ3/answers/cache_tf_warm" "$TZ3/docs/answers-key-speed.json" NS32 > /tmp/tz3-c-tf2.json
python3 -I - "$TZ3" <<'PYR2'
import json, sys, datetime
tz3 = sys.argv[1]
res = tz3 + "/results-cache.jsonl"
have = {r.get("mode") for r in map(json.loads, open(res, encoding="utf-8"))}
for mode, f in (("tf-cold", "/tmp/tz3-c-tf1.json"), ("tf-warm", "/tmp/tz3-c-tf2.json")):
    if mode in have:
        continue
    d = json.load(open(f, encoding="utf-8"))
    row = {"engine": "tensorfold", "mode": mode, "facts_ok": d.get("facts_ok"),
           "expected_sum": d.get("expected_sum"), "turns": d.get("turns"),
           "ts": datetime.datetime.now().isoformat(timespec="seconds")}
    with open(res, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"tensorfold/{mode}: facts_ok={row['facts_ok']} "
          f"t1={row['turns']['t1']['ttft_s']} t2={row['turns']['t2']['ttft_s']} t3={row['turns']['t3']['ttft_s']}")
PYR2
kill $MP3 2>/dev/null
pkill -f 'tensorfold-nativ[e]' 2>/dev/null
echo TZ3_FIX_DONE
