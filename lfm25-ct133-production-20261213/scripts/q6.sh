#!/usr/bin/env bash
# q6.sh — ТЗ №6 Этап A: качество приёмки (сервер УЖЕ запущен accept6.sh, lifecycle не трогает).
# Пункт §3.6: русский технический текст (asutp), программирование с РЕАЛЬНЫМ исполнением
# unit-тестов (q2runtest), Function Calling (native + последовательный).
# Пункт §3.5: полное заполнение окна 131072 без усечения (C128, MAXTOK 2048 — узкое место окна).
# Опционально (Q6_DIALOG=1): многоходовой диалог. temp 0 seed 4242.
set -uo pipefail
TZ6=/opt/ct128-lab/tz6; LAB=/opt/ct128-lab; LOG=$LAB/logs; S=$TZ6/scripts
STZ5=/opt/ct128-lab/tz5/scripts
TASK=/opt/ct128-lab/tz4/tasks; TZ4D=/opt/ct128-lab/tz4/docs; TZ3D=/opt/ct128-lab/tz3/docs
URL=http://127.0.0.1:8081/v1

shot() { # shot <имя> <DOCFILE> <MAXTOK> <PREFIX>
  TEST="q-$2" CFG="a6" RUN=1 PREFIX="$4" MAXTOK=$3 TEMP=0 SEED=4242 \
    RESFILE=$TZ6/raw6.jsonl DOCFILE=$2 bash $S/bench6.sh $URL 2>&1 | tail -1 > "$LOG/tz6-q-$1.json"
  echo "  [$1] $(head -c 160 "$LOG/tz6-q-$1.json")"
}
shot asutp    /tmp/tz3-asutp.txt     4096 "a6_asutp"
shot unittest "$TASK/unittest.txt"   4096 "a6_unittest"
shot docgen   "$TASK/docgen-B32.txt" 4096 "a6_docgen"

# unittest: реальное исполнение (q2runtest.py <json> <utdir>)
mkdir -p /tmp/qunit6
printf '{"answer": %s}' "$(python3 -c "import json,sys; print(json.dumps(open(sys.argv[1],encoding='utf-8').read()))" "$TZ6/answers/a6_unittest.answer.txt" 2>/dev/null)" > /tmp/tz6-uni.json
python3 -I "$LAB/lab/q2runtest.py" /tmp/tz6-uni.json /tmp/qunit6 > "$LOG/tz6-unittest-score.json" 2>&1 || true

# Function Calling (native + последовательный) — тот же блок, что f5.sh ТЗ №5
python3 -I - "$TZ6" "a6" "$URL" <<'PYFC'
import json, sys, datetime, time, urllib.request
tz6, M, url = sys.argv[1], sys.argv[2], sys.argv[3]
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
with open(tz6 + "/answers/funcall_a6.json", "w", encoding="utf-8") as f:
    json.dump({"model": M, "ts": ts, "rows": rows}, f, ensure_ascii=False, indent=1)
with open(tz6 + "/results-quality.jsonl", "a", encoding="utf-8") as f:
    for r in rows:
        f.write(json.dumps({"engine": "llamacpp", "model": M, "cfg": "a6", "run": 1, "ts": ts, **r}, ensure_ascii=False) + "\n")
for r in rows:
    print(f"  FC {r['task']}: ok={r['ok']}")
PYFC

# Многоходовой диалог (опционально — гард по времени в accept6.sh)
if [ "${Q6_DIALOG:-0}" = "1" ]; then
  python3 -I "$STZ5/dialog5.py" $URL false "$TZ6/answers/dialog_a6" \
    $TZ3D/answers-key-speed.json NS32 > "$LOG/tz6-dialog.json" 2>&1 || true
  python3 -I - "$TZ6" "$LOG/tz6-dialog.json" <<'PYD'
import json, sys, datetime
tz6, p = sys.argv[1], sys.argv[2]
try: D = json.load(open(p, encoding="utf-8")); turns = D.get("turns", {})
except Exception as e: turns = {}; print("DIALOG parse_err", str(e)[:60])
ok = bool(turns) and all(t.get("nonempty") and t.get("finish") == "stop" for t in turns.values())
t1t = (turns.get("t1") or {}).get("answer_tail", ""); t2t = (turns.get("t2") or {}).get("answer_tail", "").strip()
mem = (t2t in t1t) if (t1t and t2t) else None
ts = datetime.datetime.now().isoformat(timespec="seconds")
with open(tz6 + "/results-quality.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps({"engine": "llamacpp", "model": "dialog5", "cfg": "a6", "task": "dialog-multi",
                        "run": 1, "ok": bool(ok), "ts": ts,
                        "score": {"ok": ok, "turns": {k: {"wall_s": v.get("wall_s"), "finish": v.get("finish"),
                                                          "nonempty": v.get("nonempty")} for k, v in turns.items()},
                                  "t2_recall_t1": mem}}, ensure_ascii=False) + "\n")
print("DIALOG ok", ok, "recall", mem)
PYD
fi

# Полное заполнение окна 131072 (C128, без усечения)
OUT=$(TEST="A6-C128" CFG="a6" RUN=1 PREFIX="a6_C128" MAXTOK=2048 CACHEPROMPT=0 \
      DOCFILE=$TZ4D/prompt-C128.txt RESFILE=$TZ6/raw6.jsonl bash $S/bench6.sh $URL 2>&1 | tail -1)
echo "A6 C128: $(echo "$OUT" | python3 -I -c 'import json,sys
try:
 d=json.loads(sys.stdin.read());print("prompt_n",d.get("prompt_n"),"nonempty",d.get("nonempty"),"finish",d.get("finish"),"wall",d.get("wall_s"))
except Exception: print("BAD")' 2>/dev/null || echo BAD)"

# Офлайн-скоринг (asutp/docgen/unittest) → results-quality.jsonl
python3 -I - "$TZ6" <<'PYS'
import json, re, sys, datetime
tz6 = sys.argv[1]
def load(t):
    try: return open(f"{tz6}/answers/a6_{t}.answer.txt", encoding="utf-8").read()
    except Exception: return ""
rows = []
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
    sc = open("/opt/ct128-lab/logs/tz6-unittest-score.json", encoding="utf-8").read()
    m = re.search(r"SCORE\s+(\d+)\s*/\s*(\d+)", sc)
    rows.append(("unittest", bool(m and m.group(1) == "10"), {"raw": m.group(0) if m else sc[:60]}))
except Exception as e:
    rows.append(("unittest", False, {"err": str(e)[:50]}))
ts = datetime.datetime.now().isoformat(timespec="seconds")
with open(tz6 + "/results-quality.jsonl", "a", encoding="utf-8") as f:
    for t, ok, sc2 in rows:
        f.write(json.dumps({"engine": "llamacpp", "model": "a6", "cfg": "a6", "task": t,
                            "run": 1, "ok": bool(ok), "score": sc2, "ts": ts, "rescored": True}, ensure_ascii=False) + "\n")
for t, ok, sc2 in rows:
    print(f"  SCORED {t}: ok={bool(ok)} {json.dumps(sc2, ensure_ascii=False)[:120]}")
PYS
echo "Q6 DONE"
