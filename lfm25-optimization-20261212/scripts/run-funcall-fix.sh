#!/usr/bin/env bash
# run-funcall-fix.sh — повтор funcall-native на llama.cpp ctrl с исправленным скорингом
# (склейка стрименных фрагментов arguments). Заменяет старую строку в quality2.jsonl.
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs
pkill -f llama-server 2>/dev/null; sleep 2
for i in $(seq 1 45); do
  U=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)
  [ "${U:-99999}" -lt 2000 ] 2>/dev/null && break
  sleep 2
done
LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=none bash $LAB/lab/start-llamacpp.sh f16 > $LOG/start-funcall.log 2>&1 || { echo START_FAIL; exit 3; }
mkdir -p /tmp/qunit
# тело funcall-native (то же, что в quality2.sh)
cat > /tmp/q2tools.json <<'EOF'
{"messages": [{"role": "user", "content": "Проверь статус сервера db-master-03 с подробностями (verbose)."}],
 "tools": [{"type": "function", "function": {"name": "get_server_status",
   "description": "Возвращает статус сервера",
   "parameters": {"type": "object", "properties": {"host": {"type": "string"}, "verbose": {"type": "boolean"}},
                  "required": ["host"]}}}],
 "tool_choice": "auto", "temperature": 0.1, "top_k": 50, "repeat_penalty": 1.05, "max_tokens": 4096}
EOF
python3 -I - "$LAB" <<'PYA' > /tmp/q2out.json
import json, sys, time, urllib.request
lab = sys.argv[1]
body = json.load(open("/tmp/q2tools.json", encoding="utf-8"))
body.update({"stream": True, "stream_options": {"include_usage": True}, "cache_prompt": False})
req = urllib.request.Request("http://127.0.0.1:8081/v1/chat/completions", json.dumps(body).encode("utf-8"),
                             {"Content-Type": "application/json"})
text = []; tool = None; usage = None
with urllib.request.urlopen(req, timeout=600) as r:
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        try: obj = json.loads(line[6:])
        except Exception: continue
        if isinstance(obj.get("usage"), dict): usage = obj["usage"]
        for ch in (obj.get("choices") or []):
            d = ch.get("delta") or {}
            if d.get("content"): text.append(d["content"])
            if d.get("tool_calls"):
                tool = tool or []
                for t in d["tool_calls"]:
                    tool.append(t.get("function") or {})
print(json.dumps({"ok": True, "err": None, "gen_n": (usage or {}).get("completion_tokens"),
                  "tool_calls": tool, "answer": "".join(text)}))
PYA
python3 -I "$LAB/q2score.py" funcall-native X /tmp/q2out.json /dev/null > /tmp/q2score.json
python3 -I - "$LOG/quality2.jsonl" <<'PYW'
import json, sys
res = sys.argv[1]
sc = json.load(open("/tmp/q2score.json", encoding="utf-8"))
lines = [l for l in open(res, encoding="utf-8") if l.strip()]
keep = [l for l in lines if not ('"task": "funcall-native"' in l and '"cfg": "ctrl"' in l)]
import datetime
row = {"engine": "llamacpp", "cfg": "ctrl", "task": "funcall-native", "ok": bool(sc.get("pass")),
       "score": sc, "ts": datetime.datetime.now().isoformat(timespec="seconds")}
keep.append(json.dumps(row, ensure_ascii=False) + "\n")
open(res, "w", encoding="utf-8").writelines(keep)
print("FUNCALL_FIX:", json.dumps(sc, ensure_ascii=False))
PYW
pkill -f llama-server
echo FUNCALL_FIX_DONE
