#!/usr/bin/env bash
# quality3.sh — ТЗ №3 Этап B: качество на финальной конфигурации (--spec-type ngram-mod).
# Кванты: QAD-Q4_0 vs Q4_K_M. Задания: иглы B32/B64/B124 x2 прогона, АСУ ТП текст,
# unittest (реальное исполнение 10 assert'ов), funcall text+native (склейка arguments по индексу).
# Sampling: temp 0.1, top_k 50, repeat_penalty 1.05, max_tokens 2048 (ТЗ).
set -uo pipefail
TZ3=/opt/ct128-lab/tz3; LAB=/opt/ct128-lab; LOG=$LAB/logs
RES=$TZ3/results-quality.jsonl
URL=http://127.0.0.1:8081/v1
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }

ask() { # ask <body_file> <answer_prefix> -> JSON в /tmp/tz3-qout.json
  python3 -I - "$URL" "$1" "$2" > /tmp/tz3-qout.json <<'PYEOF'
import json, sys, time, urllib.request
url, body, outp = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), sys.argv[3]
body.update({"stream": True, "stream_options": {"include_usage": True}, "cache_prompt": False})
req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                             {"Content-Type": "application/json"})
t0 = time.time(); text = []; think = []; tool = {}; err = None; finish = None; usage = None
try:
    with urllib.request.urlopen(req, timeout=7200) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            try: obj = json.loads(line[6:])
            except Exception: continue
            if isinstance(obj.get("usage"), dict): usage = obj["usage"]
            for ch in (obj.get("choices") or []):
                if ch.get("finish_reason"): finish = ch["finish_reason"]
                d = ch.get("delta") or {}
                if d.get("content"): text.append(d["content"])
                if d.get("reasoning_content"): think.append(d["reasoning_content"])
                for t in (d.get("tool_calls") or []):
                    i = t.get("index", 0)
                    f = tool.setdefault(i, {"name": None, "arguments": ""})
                    fn = t.get("function") or {}
                    if fn.get("name"): f["name"] = fn["name"]
                    if fn.get("arguments"): f["arguments"] += fn["arguments"]
except Exception as e:
    err = str(e)[:300]
ans = "".join(text)
if err is None and outp:
    open(outp + ".answer.txt", "w", encoding="utf-8").write(ans)
    open(outp + ".think.txt", "w", encoding="utf-8").write("".join(think))
print(json.dumps({"ok": err is None, "err": err, "wall_s": round(time.time() - t0, 2),
                  "gen_n": (usage or {}).get("completion_tokens"), "finish": finish,
                  "tool_calls": tool or None, "answer": ans}, ensure_ascii=False))
PYEOF
}

body_of() { # body_of <content_file> [max_tokens]
  python3 -I - "$1" /tmp/tz3-qbody.json "${3:-2048}" <<'PYJ'
import json, sys
body = {"messages": [{"role": "user", "content": open(sys.argv[1], encoding="utf-8").read()}],
        "temperature": 0.1, "top_k": 50, "repeat_penalty": 1.05, "max_tokens": int(sys.argv[3])}
json.dump(body, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
PYJ
}

score_needle() { # score_needle <SIZE> -> score json на stdout
  python3 -I - /tmp/tz3-qout.json "$TZ3/docs/answers-key-quality.json" "$1" <<'PYS'
import json, sys
out = json.load(open("/tmp/tz3-qout.json", encoding="utf-8"))
key = json.load(open(sys.argv[2], encoding="utf-8"))[sys.argv[3]]
ans = out.get("answer") or ""
found = [v for v in key["values"] if v in ans]
alien = [v for s, d in json.load(open(sys.argv[2], encoding="utf-8")).items() for v in d["values"] if s != sys.argv[3] and v in ans]
fmt = sum(1 for c, v in zip(key["codes"], key["values"]) if f"{c}:" in ans and v in ans.split(c + ":", 1)[-1][:40])
print(json.dumps({"pass": len(found) == 3 and not alien, "found": f"{len(found)}/3",
                  "alien": alien, "fmt_ok": f"{fmt}/3", "gen_n": out.get("gen_n"),
                  "finish": out.get("finish"), "wall_s": out.get("wall_s")}, ensure_ascii=False))
PYS
}

score_funcall_text() {
  python3 -I - /tmp/tz3-qout.json <<'PYS'
import json, sys
out = json.load(sys.stdin)
ans = out.get("answer") or ""
ok, det = False, ""
try:
    j = json.loads(ans[ans.index("{"): ans.rindex("}") + 1])
    ok = j.get("name") == "get_server_status" and isinstance(j.get("arguments"), dict) \
         and j["arguments"].get("host") == "db-master-03" and j["arguments"].get("verbose") is True
    det = json.dumps(j, ensure_ascii=False)[:200]
except Exception as e:
    det = f"parse_fail: {e}"
print(json.dumps({"pass": ok, "parsed": det, "gen_n": out.get("gen_n")}, ensure_ascii=False))
PYS
}

score_funcall_native() {
  python3 -I - /tmp/tz3-qout.json <<'PYS'
import json, sys
out = json.load(sys.stdin)
tc = out.get("tool_calls")
if not tc:
    print(json.dumps({"pass": False, "detail": "no tool_calls", "gen_n": out.get("gen_n")}, ensure_ascii=False))
else:
    f = tc.get("0") or {}
    try: args = json.loads(f.get("arguments") or "{}")
    except Exception: args = {}
    ok = f.get("name") == "get_server_status" and args.get("host") == "db-master-03" and args.get("verbose") is True
    print(json.dumps({"pass": ok, "name": f.get("name"), "arguments": args, "gen_n": out.get("gen_n")}, ensure_ascii=False))
PYS
}

score_asutp() {
  python3 -I - /tmp/tz3-qout.json <<'PYS'
import json, re, sys
out = json.load(sys.stdin)
ans = out.get("answer") or ""
cjk = len([c for c in ans if '\u4e00' <= c <= '\u9fff' or '\u3040' <= c <= '\u30ff'])
terms = ["ПЛК", "PLC", "DI", "DO", "AI", "AO", "датчик", "клапан", "насос", "Modbus", "OPC"]
found = [t for t in terms if t in ans]
print(json.dumps({"pass": cjk == 0 and len(ans) > 1500 and len(found) >= 8,
                  "cjk": cjk, "len": len(ans), "terms_found": f"{len(found)}/{len(terms)}",
                  "gen_n": out.get("gen_n")}, ensure_ascii=False))
PYS
}

row() { # row <quant> <task> <run> <score_file>
  python3 -I - "$RES" "$1" "$2" "$3" "$4" <<'PYR'
import json, sys, datetime
res, quant, task, run, scf = sys.argv[1:6]
sc = json.load(open(scf, encoding="utf-8"))
row = {"engine": "llamacpp", "quant": quant, "cfg": "specmod", "task": task, "run": int(run),
       "ok": bool(sc.get("pass")), "score": sc,
       "ts": datetime.datetime.now().isoformat(timespec="seconds")}
open(res, "a", encoding="utf-8").write(json.dumps(row, ensure_ascii=False) + "\n")
PYR
}

run_quant() { # run_quant <QUANT>
  local Q=$1
  waitcool
  echo "=== QUANT $Q $(date +%H:%M:%S) gpu=$(tempC)C ==="
  if [ "$Q" = q4km ]; then
    LC_MODEL=/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-Q4_K_M.gguf \
    LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-mod \
      bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-q-$Q.log" 2>&1 || { echo START_FAIL_$Q; return 0; }
  else
    LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-mod \
      bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-q-$Q.log" 2>&1 || { echo START_FAIL_$Q; return 0; }
  fi
  local MPID
  nohup bash $TZ3/mon3.sh "$(cat $LAB/logs/llamacpp.pid)" 2 "$TZ3/thermal.csv" "qualityB-$Q" >/dev/null 2>&1 < /dev/null &
  MPID=$!
  # 1) иглы x2 прогона
  for S in B32 B64 B124; do
    for R in 1 2; do
      body_of "$TZ3/docs/prompt-$S.txt" 2048
      echo "[$Q/$S run$R] $(date +%H:%M:%S)"
      ask /tmp/tz3-qbody.json "$TZ3/answers/quality_${Q}_${S}_r${R}"
      score_needle "$S" > /tmp/tz3-qscore.json
      row "$Q" "$S-needles" "$R" /tmp/tz3-qscore.json
      echo "  -> $(cat /tmp/tz3-qscore.json)"
      sleep 2
    done
  done
  # 2) АСУ ТП
  cat > /tmp/tz3-asutp.txt <<'EOF'
Ты — инженер АСУ ТП. Опиши диагностику неисправности на участке розлива напитков.
Технологический процесс: танки хранения — насос подачи — дозатор — укупорщик — конвейер отгрузки.
Перечень датчиков: уровнемеры танков, расходомер дозатора, датчики температуры и давления, концевые выключатели клапанов.
Исполнительные механизмы: насос с частотным преобразователем, пневматические клапаны, привод конвейера.
Симптом неисправности: дозатор периодически недоливает около 5% объёма, расход неравномерный, аварийных сообщений нет.
Требуется: описать распределение сигналов DI/DO/AI/AO по модулям ПЛК (адреса), обмен ПЛК со SCADA (Modbus TCP, OPC UA),
проанализировать не менее пяти возможных причин недолива и предложить пошаговый план диагностики с приоритетами.
Ответ — структурированный технический текст на русском языке.
EOF
  body_of /tmp/tz3-asutp.txt 2048
  echo "[$Q/АСУТП] $(date +%H:%M:%S)"
  ask /tmp/tz3-qbody.json "$TZ3/answers/quality_${Q}_asutp"
  score_asutp > /tmp/tz3-qscore.json
  row "$Q" "ru-asutp" 1 /tmp/tz3-qscore.json
  echo "  -> $(cat /tmp/tz3-qscore.json)"
  # 3) unittest
  cat > /tmp/tz3-uni.txt <<'EOF'
Напиши функцию на Python:

def is_strong_password(p: str) -> bool

Правила ("сильный" пароль): длина >= 10; есть хотя бы одна цифра; есть хотя бы одна заглавная латинская буква;
есть хотя бы одна строчная латинская буква; нет пробелов. Иначе — False.
Ответ: код в одном блоке ```python ... ``` (только функция, без тестов и без ввода/вывода).
EOF
  body_of /tmp/tz3-uni.txt 2048
  echo "[$Q/unittest] $(date +%H:%M:%S)"
  ask /tmp/tz3-qbody.json "$TZ3/answers/quality_${Q}_unittest"
  python3 -I "$LAB/lab/q2runtest.py" /tmp/tz3-qout.json /tmp/qunit > /tmp/tz3-qscore.json
  row "$Q" "unittest" 1 /tmp/tz3-qscore.json
  echo "  -> $(cat /tmp/tz3-qscore.json)"
  # 4) funcall text + native
  cat > /tmp/tz3-fc.txt <<'EOF'
Тебе доступен инструмент get_server_status(host: string, verbose: boolean) — возвращает статус сервера.
Ответь ТОЛЬКО одним JSON-объектом без пояснений в формате:
{"name": "<имя инструмента>", "arguments": {<аргументы вызова>}}
Задача: проверь статус сервера db-master-03 с подробностями (verbose).
EOF
  body_of /tmp/tz3-fc.txt 2048
  ask /tmp/tz3-qbody.json "$TZ3/answers/quality_${Q}_funcall-text"
  score_funcall_text > /tmp/tz3-qscore.json
  row "$Q" "funcall-text" 1 /tmp/tz3-qscore.json
  echo "  -> funcall-text: $(cat /tmp/tz3-qscore.json)"
  cat > /tmp/tz3-fcn.json <<'EOF'
{"messages": [{"role": "user", "content": "Проверь статус сервера db-master-03 с подробностями (verbose)."}],
 "tools": [{"type": "function", "function": {"name": "get_server_status",
   "description": "Возвращает статус сервера",
   "parameters": {"type": "object", "properties": {"host": {"type": "string"}, "verbose": {"type": "boolean"}},
                  "required": ["host"]}}}],
 "tool_choice": "auto", "temperature": 0.1, "top_k": 50, "repeat_penalty": 1.05, "max_tokens": 2048}
EOF
  ask /tmp/tz3-fcn.json "$TZ3/answers/quality_${Q}_funcall-native"
  score_funcall_native > /tmp/tz3-qscore.json
  row "$Q" "funcall-native" 1 /tmp/tz3-qscore.json
  echo "  -> funcall-native: $(cat /tmp/tz3-qscore.json)"
  kill $MPID 2>/dev/null
  pkill -f 'llama-serve[r]' 2>/dev/null
  sleep 4
}

run_quant q4k0
run_quant q4km
echo QUALITYB_DONE
