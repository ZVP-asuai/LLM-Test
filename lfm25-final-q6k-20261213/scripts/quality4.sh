#!/usr/bin/env bash
# quality4.sh <MODEL_TAG> [Q6K_FLAGS_ENV...] — ТЗ №4 Этап E: качество.
# Задания: 1 АСУ ТП (reuse ТЗ№3 промпт), 2 unittest (реальное исполнение), 3 funcall native,
# 4 funcall последовательный (новый), 5 математика/логика (новое), 6 иглы B124 (reuse, бюджет 4096),
# 7 анализ документа + генерация нового текста (новое), 8 многоходовой диалог (dialog4).
# temp 0, seed 4242 (воспроизводимость), бюджет 4096. Результаты → results-quality.jsonl.
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LAB=/opt/ct128-lab; LOG=$LAB/logs; S=$TZ4/scripts
M=${1:?model tag}; shift || true
URL=http://127.0.0.1:8081/v1
RES=$TZ4/results-quality.jsonl
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
waitup() { local i; sleep 5; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }

waitcool
T0=$(date +%s)
env "$@" bash $S/start4.sh > "$LOG/tz4-quality-$M.log" 2>&1
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "QUALITY $M START_FAIL w$W"; exit 3; fi
LOADS=$(( $(date +%s) - T0 ))
echo "QUALITY $M up, load=${LOADS}s"
nohup bash $S/mon4.sh "$(cat $LOG/tz4-llama.pid)" 2 "$TZ4/thermal.csv" "quality-$M" >/dev/null 2>&1 < /dev/null &
MP=$!
CFG=$(echo "$*" | tr ' =' '__' | tr -d '/')

# --- однотактные задания через bench4 (raw4.jsonl), ответы сохраняются ---
shot() { # shot <TESTNAME> <DOCFILE> <MAXTOK> <PREFIX>
  TEST="q-$2" CFG="$M-$CFG" RUN=1 PREFIX="$4" MAXTOK=$3 TEMP=0 SEED=4242 \
    RESFILE=raw4.jsonl DOCFILE=$2 bash $S/bench4.sh $URL 2>&1 | tail -1 > "$LOG/tz4-q-$1.json"
  echo "  [$1] $(head -c 200 "$LOG/tz4-q-$1.json")"
}
shot asutp  /tmp/tz3-asutp.txt                4096 "quality_${M}_asutp"
shot unittest "$TZ4/tasks/unittest.txt"       4096 "quality_${M}_unittest"
shot math   "$TZ4/tasks/math4.txt"            4096 "quality_${M}_math"
shot docgen "$TZ4/tasks/docgen-B32.txt"       4096 "quality_${M}_docgen"
shot needle124 /opt/ct128-lab/tz3/docs/prompt-B124.txt 4096 "quality_${M}_needle124"

# --- unittest: реальное исполнение (тот же q2runtest.py ТЗ №2, не изменялся) ---
mkdir -p /tmp/qunit4
printf '{"answer": %s}' "$(python3 -c "import json,sys; print(json.dumps(open(sys.argv[1],encoding='utf-8').read()))" "/opt/ct128-lab/tz4/answers/quality_${M}_unittest.answer.txt" 2>/dev/null)" > /tmp/tz4-uni-$M.json
python3 -I "$LAB/lab/q2runtest.py" "/tmp/tz4-uni-$M.json" /tmp/qunit4 > "$LOG/tz4-q-unittest-score.json" 2>&1 || true

# --- funcall native (reuse ТЗ№3 тела запроса) + последовательный (новый) ---
python3 -I - "$TZ4" "$M" "$URL" <<'PYF'
import json, sys, datetime, time, urllib.request
tz4, M, url = sys.argv[1], sys.argv[2], sys.argv[3]
def chat(body, timeout=600):
    body.update({"stream": True, "stream_options": {"include_usage": True},
                 "cache_prompt": False, "seed": 4242, "max_tokens": 4096})
    req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    tool = {}; usage = {}; finish = None; t0 = time.time(); tt_c = None
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            try: obj = json.loads(line[6:])
            except Exception: continue
            if isinstance(obj.get("usage"), dict): usage = obj["usage"]
            for ch in (obj.get("choices") or []):
                if ch.get("finish_reason"): finish = ch["finish_reason"]
                for t in (ch.get("delta") or {}).get("tool_calls") or []:
                    i = t.get("index", 0)
                    f = tool.setdefault(i, {"name": None, "arguments": ""})
                    fn = t.get("function") or {}
                    if fn.get("name"): f["name"] = fn["name"]
                    if fn.get("arguments"): f["arguments"] += fn["arguments"]
    return tool, usage, finish, round(time.time() - t0, 2), tt_c

def args0(tool):
    f0 = tool.get(0, {})
    try: return json.loads(f0.get("arguments") or "{}")
    except Exception: return {}

rows = []
# 3) funcall native: один вызов get_server_status
body = json.load(open("/tmp/tz3-fcn.json", encoding="utf-8"))
tool, usage, finish, wall, _ = chat(json.loads(json.dumps(body)))
a = args0(tool)
ok = tool.get(0, {}).get("name") == "get_server_status" \
     and a.get("host") == "db-master-03" and a.get("verbose") is True
rows.append({"task": "funcall-native", "ok": ok,
             "score": {"pass": ok, "name": tool.get(0, {}).get("name"), "arguments": a,
                       "gen_n": usage.get("completion_tokens")}, "finish": finish, "wall_s": wall})
# 4) funcall последовательный: статус → (деградация) → рестарт
TOOLS = [
 {"type": "function", "function": {"name": "get_server_status",
   "description": "Получить статус сервера по имени хоста.",
   "parameters": {"type": "object", "properties": {"host": {"type": "string"}},
                  "required": ["host"]}}},
 {"type": "function", "function": {"name": "restart_service",
   "description": "Перезапустить сервис на указанном хосте. Вызывать только при подтверждённой деградации.",
   "parameters": {"type": "object", "properties": {"host": {"type": "string"}, "service": {"type": "string"}},
                  "required": ["host", "service"]}}}]
msgs = [{"role": "system", "content": "Ты дежурный инженер АСУ ТП. Используй инструменты по необходимости."},
        {"role": "user", "content": "Проверь статус сервера db-master-03. Если сервис pgsql деградировал — перезапусти его на том же хосте."}]
calls_ok = []
for step in range(2):
    body2 = {"messages": msgs, "tools": TOOLS, "tool_choice": "auto"}
    tool, usage, finish, wall, _ = chat(json.loads(json.dumps(body2)))
    if not tool:
        calls_ok.append((step, "no_call", {})); msgs.append({"role": "assistant", "content": ""})
        break
    name = tool.get(0, {}).get("name"); a = args0(tool)
    calls_ok.append((step, name, a))
    msgs.append({"role": "assistant", "content": None,
                 "tool_calls": [{"id": f"call_{step}", "type": "function",
                                 "function": {"name": name, "arguments": tool[0]["arguments"]}}]})
    if step == 0 and name == "get_server_status":
        msgs.append({"role": "tool", "tool_call_id": "call_0",
                     "content": json.dumps({"host": "db-master-03", "service": "pgsql",
                                            "state": "degraded", "lag_s": 187})})
    else:
        break
seq_ok = (len(calls_ok) >= 2 and calls_ok[0][1] == "get_server_status"
          and calls_ok[0][2].get("host") == "db-master-03"
          and calls_ok[1][1] == "restart_service"
          and calls_ok[1][2].get("host") == "db-master-03"
          and calls_ok[1][2].get("service") == "pgsql")
rows.append({"task": "funcall-seq", "ok": bool(seq_ok),
             "score": {"pass": bool(seq_ok), "calls": [[c[0], c[1], c[2]] for c in calls_ok]}})

res = tz4 + "/results-quality.jsonl"
for r in rows:
    with open(res, "a", encoding="utf-8") as f:
        f.write(json.dumps({"engine": "llamacpp", "model": M, "cfg": M, "run": 1,
                            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
                            **r}, ensure_ascii=False) + "\n")
    print(f"  [{r['task']}] ok={r['ok']} {json.dumps(r['score'], ensure_ascii=False)[:180]}")
PYF

# --- 8) многоходовой диалог ---
python3 -I "$S/dialog4.py" $URL false "$TZ4/answers/dialog_$M" \
  /opt/ct128-lab/tz3/docs/answers-key-speed.json NS32 > "$LOG/tz4-q-dialog-$M.json" 2>&1 || true
python3 -I - "$TZ4" "$M" "$LOG/tz4-q-dialog-$M.json" <<'PYD'
import json, sys, datetime
tz4, M, f = sys.argv[1], sys.argv[2], sys.argv[3]
try: d = json.load(open(f, encoding="utf-8"))
except Exception as e:
    d = {"facts_ok": False, "err": str(e)[:150]}
res = tz4 + "/results-quality.jsonl"
row = {"engine": "llamacpp", "model": M, "cfg": M, "task": "dialog-multi", "run": 1,
       "ok": bool(d.get("facts_ok")),
       "score": {"pass": bool(d.get("facts_ok")), "expected_sum": d.get("expected_sum"),
                 "turns": d.get("turns"), "err": d.get("err")},
       "ts": datetime.datetime.now().isoformat(timespec="seconds")}
with open(res, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
print(f"  [dialog-multi] ok={row['ok']}")
PYD

kill $MP 2>/dev/null
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4

# --- офлайн-скоринг однотактных ответов (урок ТЗ №3: файлы через argv, не stdin) ---
python3 -I - "$TZ4" "$M" <<'PYS'
import json, sys, datetime, re
tz4, M = sys.argv[1], sys.argv[2]
def load_ans(name):
    try: return open(f"{tz4}/answers/{name}.answer.txt", encoding="utf-8").read()
    except Exception: return ""
def cjk(s): return len([c for c in s if '\u4e00' <= c <= '\u9fff' or '\u3040' <= c <= '\u30ff'])
def rawrow(name):
    try:
        for l in open(f"{tz4}/raw4.jsonl", encoding="utf-8"):
            r = json.loads(l)
            if r["cfg"].startswith(M) and r["test"] == "q-" + name:
                return r
    except Exception: pass
    return {}
terms = ["ПЛК", "PLC", "DI", "DO", "AI", "AO", "датчик", "клапан", "насос", "Modbus", "OPC"]
sc = {}
# 1 АСУ ТП
a = load_ans(f"quality_{M}_asutp"); r = rawrow("asutp")
fnd = [t for t in terms if t in a]
sc["asutp"] = {"pass": cjk(a) == 0 and len(a) > 1500 and len(fnd) >= 8, "cjk": cjk(a),
               "len": len(a), "terms_found": f"{len(fnd)}/{len(terms)}", "finish": r.get("finish")}
# 5 математика/логика
a = load_ans(f"quality_{M}_math"); r = rawrow("math")
n995 = "995" in a; n3780 = "3780" in a
neg = bool(re.search(r"нет|не актив|невозмож|A не|А не", a, re.I))
sc["math"] = {"pass": n995 and n3780 and neg and cjk(a) == 0, "p1_995": n995, "p2_3780": n3780,
              "p3_negation": neg, "cjk": cjk(a), "finish": r.get("finish")}
# 7 анализ + генерация
a = load_ans(f"quality_{M}_docgen"); r = rawrow("docgen")
kw = ["опрос датчиков", "ротация ключей", "архив трендов", "аудит доступа", "резервное копирование",
      "тест резервирования", "инвентаризация", "обмен"]
hits = sum(1 for k in kw if k in a)
has_list = bool(re.search(r"(^|\n)\s*(\d[\.\)]|[-*•])", a))
sc["docgen"] = {"pass": len(a) > 1500 and cjk(a) == 0 and hits >= 2 and has_list, "len": len(a),
                "kw_hits": hits, "has_list": has_list, "cjk": cjk(a), "finish": r.get("finish")}
# 6 иглы B124 (ключ ТЗ №3)
try:
    key = json.load(open("/opt/ct128-lab/tz3/docs/answers-key-quality.json", encoding="utf-8"))["B124"]
    a = load_ans(f"quality_{M}_needle124"); r = rawrow("needle124")
    found = sum(1 for v in key["values"] if v in a)
    wrong = sum(1 for k in key["values"]
                for v2 in key["values"] if v2 != k and k[:6] in a and v2[:6] in a)
    sc["needle124"] = {"pass": found == 3, "found": f"{found}/3", "confused": wrong,
                       "finish": r.get("finish"), "prompt_n": r.get("prompt_n")}
except Exception as e:
    sc["needle124"] = {"pass": False, "err": str(e)[:120]}
# 2 unittest score из q2runtest
try:
    u = json.load(open(f"{tz4}/../logs/tz4-q-unittest-score.json".replace(tz4 + "/", "/opt/ct128-lab/"), encoding="utf-8")) \
        if False else json.load(open("/opt/ct128-lab/logs/tz4-q-unittest-score.json", encoding="utf-8"))
except Exception:
    u = {"pass": False, "raw": "score_missing"}
r = rawrow("unittest")
sc["unittest"] = {"pass": bool(u.get("pass")), "raw": u.get("raw", "")[:100],
                  "code_extracted": u.get("code_extracted"), "finish": r.get("finish")}
res = tz4 + "/results-quality.jsonl"
with open(res, "a", encoding="utf-8") as f:
    for task, s in sc.items():
        f.write(json.dumps({"engine": "llamacpp", "model": M, "cfg": M, "task": task, "run": 1,
                            "ok": bool(s.get("pass")), "score": s,
                            "ts": datetime.datetime.now().isoformat(timespec="seconds")},
                           ensure_ascii=False) + "\n")
        print(f"  SCORED {M}/{task}: ok={s.get('pass')} {json.dumps(s, ensure_ascii=False)[:160]}")
PYS
echo "QUALITY $M DONE"
