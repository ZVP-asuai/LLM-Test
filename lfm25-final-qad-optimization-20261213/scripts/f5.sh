#!/usr/bin/env bash
# f5.sh — ТЗ №5 этап F: качество финальной конфигурации (env LC_* задаёт run5.sh, F5_CFG — метка).
# Те же 8 типов заданий и сиды, что в ТЗ №4 (сравнение «до» = ответы ТЗ №4 q4_0).
# temp 0 seed 4242; бюджет 4096 (C128 — 2048). Строки → raw5.jsonl + results-quality.jsonl.
set -uo pipefail
TZ5=/opt/ct128-lab/tz5; LAB=/opt/ct128-lab; LOG=$LAB/logs; S=$TZ5/scripts
TASK=/opt/ct128-lab/tz4/tasks; TZ3D=/opt/ct128-lab/tz3/docs; TZ4D=/opt/ct128-lab/tz4/docs
URL=http://127.0.0.1:8081/v1; RES=$TZ5/results-quality.jsonl
CFG=${F5_CFG:-ctrl}
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
waitup() { local i; sleep 5; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }
waitcool
T0=$(date +%s)
bash $S/start5.sh > "$LOG/tz5-f-start.log" 2>&1
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "F5 START_FAIL w$W"; exit 3; fi
echo "F5 $CFG up load=$(( $(date +%s) - T0 ))s"
nohup bash $S/mon5.sh "$(cat $LOG/tz5-llama.pid)" 2 "$TZ5/thermal.csv" "F-$CFG" >/dev/null 2>&1 < /dev/null &
MOP=$!

shot() { # shot <имя> <DOCFILE> <MAXTOK> <PREFIX>
  TEST="q-$2" CFG="f5-$CFG" RUN=1 PREFIX="$4" MAXTOK=$3 TEMP=0 SEED=4242 \
    RESFILE=$TZ5/raw5.jsonl DOCFILE=$2 bash $S/bench5.sh $URL 2>&1 | tail -1 > "$LOG/tz5-f-$1.json"
  echo "  [$1] $(head -c 160 "$LOG/tz5-f-$1.json")"
}
shot asutp    /tmp/tz3-asutp.txt          4096 "f5_${CFG}_asutp"
shot unittest "$TASK/unittest.txt"        4096 "f5_${CFG}_unittest"
shot math     "$TASK/math4.txt"           4096 "f5_${CFG}_math"
shot docgen   "$TASK/docgen-B32.txt"      4096 "f5_${CFG}_docgen"
shot needle124 $TZ3D/prompt-B124.txt      4096 "f5_${CFG}_needle124"

# unittest: реальное исполнение (q2runtest.py <json> <utdir>)
mkdir -p /tmp/qunit5
printf '{"answer": %s}' "$(python3 -c "import json,sys; print(json.dumps(open(sys.argv[1],encoding='utf-8').read()))" "$TZ5/answers/f5_${CFG}_unittest.answer.txt" 2>/dev/null)" > /tmp/tz5-uni.json
python3 -I "$LAB/lab/q2runtest.py" /tmp/tz5-uni.json /tmp/qunit5 > "$LOG/tz5-f-unittest-score.json" 2>&1 || true

# Function Calling (native + последовательный) — блок с фиксом import time
python3 -I - "$TZ5" "f5-$CFG" "$URL" <<'PYFC'
import json, sys, datetime, time, urllib.request
tz5, M, url = sys.argv[1], sys.argv[2], sys.argv[3]
def chat(body, timeout=600):
    body.update({"stream": True, "stream_options": {"include_usage": True},
                 "cache_prompt": False, "seed": 4242, "max_tokens": 4096})
    req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    tool = {}; usage = {}; finish = None; t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]": continue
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
    return tool, usage, finish, round(time.time() - t0, 2)
def args0(tool):
    try: return json.loads(tool.get(0, {}).get("arguments") or "{}")
    except Exception: return {}
rows = []
body = json.load(open("/tmp/tz3-fcn.json", encoding="utf-8"))
tool, usage, finish, wall = chat(json.loads(json.dumps(body)))
a = args0(tool)
ok = tool.get(0, {}).get("name") == "get_server_status" and a.get("host") == "db-master-03" and a.get("verbose") is True
rows.append({"task": "funcall-native", "ok": bool(ok), "score": {"pass": bool(ok),
             "name": tool.get(0, {}).get("name"), "arguments": a}, "finish": finish, "wall_s": wall})
TOOLS = [
 {"type": "function", "function": {"name": "get_server_status", "description": "Получить статус сервера по имени хоста.",
   "parameters": {"type": "object", "properties": {"host": {"type": "string"}}, "required": ["host"]}}},
 {"type": "function", "function": {"name": "restart_service", "description": "Перезапустить сервис на указанном хосте. Вызывать только при подтверждённой деградации.",
   "parameters": {"type": "object", "properties": {"host": {"type": "string"}, "service": {"type": "string"}}, "required": ["host", "service"]}}}]
msgs = [{"role": "system", "content": "Ты дежурный инженер АСУ ТП. Используй инструменты по необходимости."},
        {"role": "user", "content": "Проверь статус сервера db-master-03. Если сервис pgsql деградировал — перезапусти его на том же хосте."}]
calls = []
for step in range(2):
    tool, usage, finish, wall = chat(json.loads(json.dumps({"messages": msgs, "tools": TOOLS, "tool_choice": "auto"})))
    if not tool:
        calls.append([step, "no_call", {}]); break
    name = tool.get(0, {}).get("name"); a = args0(tool)
    calls.append([step, name, a])
    msgs.append({"role": "assistant", "content": None, "tool_calls": [{"id": f"call_{step}", "type": "function",
                 "function": {"name": name, "arguments": tool[0]["arguments"]}}]})
    if step == 0 and name == "get_server_status":
        msgs.append({"role": "tool", "tool_call_id": "call_0",
                     "content": json.dumps({"host": "db-master-03", "service": "pgsql", "state": "degraded", "lag_s": 187})})
    else: break
seq_ok = (len(calls) >= 2 and calls[0][1] == "get_server_status" and calls[0][2].get("host") == "db-master-03"
          and calls[1][1] == "restart_service" and calls[1][2].get("host") == "db-master-03"
          and calls[1][2].get("service") == "pgsql")
rows.append({"task": "funcall-seq", "ok": bool(seq_ok), "score": {"pass": bool(seq_ok), "calls": calls}})
ts = datetime.datetime.now().isoformat(timespec="seconds")
with open(tz5 + "/answers/funcall_f5.json", "w", encoding="utf-8") as f:
    json.dump({"model": M, "ts": ts, "rows": rows}, f, ensure_ascii=False, indent=1)
with open(tz5 + "/results-quality.jsonl", "a", encoding="utf-8") as f:
    for r in rows:
        f.write(json.dumps({"engine": "llamacpp", "model": M, "cfg": "f5", "run": 1, "ts": ts, **r}, ensure_ascii=False) + "\n")
for r in rows:
    print(f"  FC {r['task']}: ok={r['ok']}")
PYFC

# Многоходовой диалог (dialog5, NS32, ключи ТЗ №3)
python3 -I "$S/dialog5.py" $URL false "$TZ5/answers/dialog_f5" \
  $TZ3D/answers-key-speed.json NS32 > "$LOG/tz5-f-dialog.json" 2>&1 || true
python3 -I - "$TZ5" "$CFG" "$LOG/tz5-f-dialog.json" <<'PYD'
import json, sys, datetime
tz5, M, p = sys.argv[1], sys.argv[2], sys.argv[3]
try: D = json.load(open(p, encoding="utf-8")); turns = D.get("turns", {})
except Exception as e: turns = {}; print("DIALOG parse_err", str(e)[:60])
ok = bool(turns) and all(t.get("nonempty") and t.get("finish") == "stop" for t in turns.values())
t1t = (turns.get("t1") or {}).get("answer_tail", ""); t2t = (turns.get("t2") or {}).get("answer_tail", "").strip()
mem = (t2t in t1t) if (t1t and t2t) else None
ts = datetime.datetime.now().isoformat(timespec="seconds")
with open(tz5 + "/results-quality.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps({"engine": "llamacpp", "model": "f5-" + M, "cfg": "f5", "task": "dialog-multi",
                        "run": 1, "ok": bool(ok), "ts": ts,
                        "score": {"ok": ok, "turns": {k: {"wall_s": v.get("wall_s"), "finish": v.get("finish"),
                                                          "nonempty": v.get("nonempty")} for k, v in turns.items()},
                                  "t2_recall_t1": mem}}, ensure_ascii=False) + "\n")
print("DIALOG ok", ok, "recall", mem)
PYD

# Полное заполнение окна 131072 (C128, без усечения)
OUT=$(TEST="F-C128" CFG="f5-$CFG" RUN=1 PREFIX="f5_${CFG}_C128" MAXTOK=2048 CACHEPROMPT=0 \
      DOCFILE=$TZ4D/prompt-C128.txt RESFILE=$TZ5/raw5.jsonl bash $S/bench5.sh $URL 2>&1 | tail -1)
echo "F5 C128: $(echo "$OUT" | python3 -I -c 'import json,sys
try:
 d=json.loads(sys.stdin.read());print("prompt_n",d.get("prompt_n"),"trunc",d.get("prompt_n")!=127978,"nonempty",d.get("nonempty"),"finish",d.get("finish"))
except Exception: print("BAD")' 2>/dev/null || echo BAD)"

# Офлайн-скоринг (математика/иглы/asutp/docgen) → results-quality.jsonl
python3 -I - "$TZ5" "$CFG" <<'PYS'
import json, re, sys, datetime
tz5, M = sys.argv[1], sys.argv[2]
key = json.load(open("/opt/ct128-lab/tz3/docs/answers-key-quality.json", encoding="utf-8"))["B124"]
def load(t):
    try: return open(f"{tz5}/answers/f5_{M}_{t}.answer.txt", encoding="utf-8").read()
    except Exception: return ""
rows = []
c = load("math")
a1 = bool(re.search(r"995", c)); a2 = bool(re.search(r"3780", c))
a3 = bool(re.search(r"(не\s+активен|неактивен|невозможно|не\s+может|сигнал\s+A\s+не|ложн|нет\s*[,.]|—\s*нет)", c, re.I))
rows.append(("math", a1 and a2 and a3, {"a1_995": a1, "a2_3780": a2, "a3_no": a3}))
c = load("needle124")
items = key["codes"] + key["values"]
found = [x for x in items if x in c]
rows.append(("needle124", len(found) == 6, {"found": f"{len(found)}/6", "missing": [x for x in items if x not in c]}))
c = load("asutp")
kws = ["DI", "DO", "AI", "AO", "Modbus", "OPC", "SCADA", "причин", "приорит", "диагност", "ПЛК"]
hits = [k for k in kws if re.search(re.escape(k), c, re.I)]
causes = len(re.findall(r"(?m)^\s*\d+\s*[.)]", c))
rows.append(("asutp", len(hits) >= 8 and causes >= 5 and len(c) > 1500, {"kw_hits": len(hits), "causes": causes, "chars": len(c)}))
c = load("docgen")
cjk = len(re.findall(r"[\u4e00-\u9fff]", c))
kw2 = ["выгружено", "канал", "простой", "сообщений", "калибровк", "резервн", "retention", "ГиБ"]
rows.append(("docgen", cjk == 0 and len(c) > 1500, {"cjk": cjk, "chars": len(c), "kw_hits": len([k for k in kw2 if k.lower() in c.lower()])}))
try:
    sc = open("/opt/ct128-lab/logs/tz5-f-unittest-score.json", encoding="utf-8").read()
    m = re.search(r"SCORE\s+(\d+)\s*/\s*(\d+)", sc)
    rows.append(("unittest", bool(m and m.group(1) == "10"), {"raw": m.group(0) if m else sc[:60]}))
except Exception as e:
    rows.append(("unittest", False, {"err": str(e)[:50]}))
ts = datetime.datetime.now().isoformat(timespec="seconds")
with open(tz5 + "/results-quality.jsonl", "a", encoding="utf-8") as f:
    for t, ok, sc2 in rows:
        f.write(json.dumps({"engine": "llamacpp", "model": "f5-" + M, "cfg": "f5", "task": t,
                            "run": 1, "ok": bool(ok), "score": sc2, "ts": ts, "rescored": True}, ensure_ascii=False) + "\n")
for t, ok, sc2 in rows:
    print(f"  SCORED {t}: ok={bool(ok)} {json.dumps(sc2, ensure_ascii=False)[:120]}")
PYS

kill $MOP 2>/dev/null
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 3
echo "F5 $CFG DONE $(date -Iseconds)"
