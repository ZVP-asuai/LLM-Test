#!/usr/bin/env bash
# quality2.sh — ТЗ№2 Этап 5: новый тест качества. Использование: quality2.sh <ENGINE> <URL>
# Задания:
#  Q32/Q64/Q128 — вспоминание 3 игл (10%/50%/90%) из НЕповторяющихся документов;
#    sampling по рекомендации Liquid: temperature 0.1, top_k 50, repeat_penalty 1.05;
#    max_tokens 4096 (не обрезать размышления; Q128-документ укорочен генератором до ~126.6K).
#  funcall-text — вызов инструмента строгим JSON в тексте (сравнимо между движками).
#  funcall-native — нативные tools (OpenAI tool_calls); без поддержки фиксируется в detail.
#  unittest — модель пишет is_strong_password, код РЕАЛЬНО исполняется (10 assert'ов).
# Итог: logs/quality2.jsonl + полные тексты в logs/answers/q2_*.answer.txt.
set -uo pipefail
ENGINE=$1; URL=$2
CFG=${BENCH_CFG:-base}; MAXTOK=${Q_MAX_TOKENS:-4096}
LAB=/opt/ct128-lab/lab; LOG=/opt/ct128-lab/logs; PROMPTS=$LOG/prompts; KEYF=$LOG/answers-key.json
RES=$LOG/quality2.jsonl; UTDIR=/tmp/qunit; OUTJ=/tmp/q2out.json; SCJ=/tmp/q2score.json
mkdir -p "$UTDIR" "$LOG/answers"
# Q2_TESTS — фильтр заданий (для частичного прогона, напр. "Q32-needles unittest"); по умолчанию все
has() { case " ${Q2_TESTS:-all} " in *" $1 "*) return 0;; *) return 1;; esac; }
[ "${Q2_TESTS:-all}" = all ] && Q2_TESTS="Q32-needles Q64-needles Q128-needles funcall-text funcall-native unittest"

ask() { # ask <body_file> <answer_prefix> -> JSON в $OUTJ
  python3 -I - "$URL" "$1" "$2" > "$OUTJ" <<'PYEOF'
import json, sys, time, urllib.request
url, body, outp = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), sys.argv[3]
body.update({"stream": True, "stream_options": {"include_usage": True}, "cache_prompt": False})
req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                             {"Content-Type": "application/json"})
t0 = time.time(); text = []; think = []; tool = None; finish = None; err = None; usage = None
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
                if d.get("tool_calls"):
                    tool = tool or []
                    for tc in d["tool_calls"]:
                        tool.append(tc.get("function") or {})
except Exception as e:
    err = str(e)[:300]
ans = "".join(text)
if err is None and outp:
    open(outp + ".answer.txt", "w", encoding="utf-8").write(ans)
    open(outp + ".think.txt", "w", encoding="utf-8").write("".join(think))
print(json.dumps({"ok": err is None, "err": err, "wall_s": round(time.time() - t0, 2),
                  "gen_n": (usage or {}).get("completion_tokens"), "finish": finish,
                  "tool_calls": tool, "answer": ans, "think_len": len("".join(think))},
                 ensure_ascii=False))
PYEOF
}

body_of() { # body_of <content_file> -> /tmp/q2body.json (sampling 0.1/50/1.05)
  python3 -I - "$1" /tmp/q2body.json "$MAXTOK" <<'PYJ'
import json, sys
body = {"messages": [{"role": "user", "content": open(sys.argv[1], encoding="utf-8").read()}],
        "temperature": 0.1, "top_k": 50, "repeat_penalty": 1.05, "max_tokens": int(sys.argv[3])}
json.dump(body, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
PYJ
}

row() { # row <task> — берёт $SCJ и $ENGINE/$CFG
  python3 -I - "$RES" "$1" "$SCJ" "$ENGINE" "$CFG" <<'PYR'
import json, sys, datetime
res, task, scf, eng, cfg = sys.argv[1:6]
sc = json.load(open(scf, encoding="utf-8"))
row = {"engine": eng, "cfg": cfg, "task": task, "ok": bool(sc.get("pass")),
       "score": sc, "ts": datetime.datetime.now().isoformat(timespec="seconds")}
open(res, "a", encoding="utf-8").write(json.dumps(row, ensure_ascii=False) + "\n")
PYR
}

# --- 1-3: needle recall Q32/Q64/Q128 ---
for S in Q32 Q64 Q128; do
  has "$S-needles" || continue
  PF="$PROMPTS/prompt-$S.txt"; [ -f "$PF" ] || { echo "нет $PF — сначала make-quality-prompts.py"; exit 2; }
  body_of "$PF"
  echo "[$ENGINE/$S] $(date +%H:%M:%S) запрос..."
  ask /tmp/q2body.json "$LOG/answers/q2_${ENGINE}_${S}_${CFG}"
  python3 -I "$LAB/q2score.py" needle "$S" "$OUTJ" "$KEYF" > "$SCJ"
  row "$S-needles"
  echo "  -> $S: $(cat "$SCJ")"
  sleep 2
done

# --- 4: funcall-text ---
has funcall-text || { echo "[skip funcall-text]"; }
if has funcall-text; then
cat > "$UTDIR/funcall-text.txt" <<'EOF'
Тебе доступен инструмент get_server_status(host: string, verbose: boolean) — возвращает статус сервера.
Ответь ТОЛЬКО одним JSON-объектом без пояснений в формате:
{"name": "<имя инструмента>", "arguments": {<аргументы вызова>}}
Задача: проверь статус сервера db-master-03 с подробностями (verbose).
EOF
body_of "$UTDIR/funcall-text.txt"
echo "[$ENGINE/funcall-text] $(date +%H:%M:%S) запрос..."
ask /tmp/q2body.json "$LOG/answers/q2_${ENGINE}_funcall-text_${CFG}"
python3 -I "$LAB/q2score.py" funcall-text X "$OUTJ" "$KEYF" > "$SCJ"
row "funcall-text"
echo "  -> funcall-text: $(cat "$SCJ")"
fi

# --- 5: funcall-native ---
has funcall-native || { echo "[skip funcall-native]"; }
if has funcall-native; then
cat > /tmp/q2tools.json <<'EOF'
{"messages": [{"role": "user", "content": "Проверь статус сервера db-master-03 с подробностями (verbose)."}],
 "tools": [{"type": "function", "function": {"name": "get_server_status",
   "description": "Возвращает статус сервера",
   "parameters": {"type": "object", "properties": {"host": {"type": "string"}, "verbose": {"type": "boolean"}},
                  "required": ["host"]}}}],
 "tool_choice": "auto", "temperature": 0.1, "top_k": 50, "repeat_penalty": 1.05, "max_tokens": 4096}
EOF
echo "[$ENGINE/funcall-native] $(date +%H:%M:%S) запрос..."
ask /tmp/q2tools.json "$LOG/answers/q2_${ENGINE}_funcall-native_${CFG}"
python3 -I "$LAB/q2score.py" funcall-native X "$OUTJ" "$KEYF" > "$SCJ"
row "funcall-native"
echo "  -> funcall-native: $(cat "$SCJ")"
fi

# --- 6: unittest (код исполняется реально) ---
has unittest || { echo "[skip unittest]"; }
if has unittest; then
cat > "$UTDIR/unittest.txt" <<'EOF'
Напиши функцию на Python:

def is_strong_password(p: str) -> bool

Правила ("сильный" пароль): длина >= 10; есть хотя бы одна цифра; есть хотя бы одна заглавная латинская буква;
есть хотя бы одна строчная латинская буква; нет пробелов. Иначе — False.
Ответ: код в одном блоке ```python ... ``` (только функция, без тестов и без ввода/вывода).
EOF
body_of "$UTDIR/unittest.txt"
echo "[$ENGINE/unittest] $(date +%H:%M:%S) запрос..."
ask /tmp/q2body.json "$LOG/answers/q2_${ENGINE}_unittest_${CFG}"
python3 -I "$LAB/q2runtest.py" "$OUTJ" "$UTDIR" > "$SCJ"
row "unittest"
echo "  -> unittest: $(cat "$SCJ")"
fi

echo "== quality2 DONE =="
