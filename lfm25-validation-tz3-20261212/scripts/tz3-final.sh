#!/usr/bin/env bash
# tz3-final.sh — ТЗ №3 хвосты: АСУТП на бюджете 4096 (обнаружено усечение reasoning при 2048)
# и проверка точности NGRAM-MOD с LLAMA_ARG_SPEC_DRAFT_P_SPLIT=0 на длинной генерации.
set -uo pipefail
TZ3=/opt/ct128-lab/tz3; LAB=/opt/ct128-lab; LOG=$LAB/logs
RES=$TZ3/results-quality.jsonl
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && break; sleep 10; done

asutp_run() { # asutp_run <QUANT>
  local Q=$1
  if [ "$Q" = q4km ]; then
    LC_MODEL=/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-Q4_K_M.gguf \
    LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-mod \
      bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-q-$Q-4096.log" 2>&1 || { echo START_FAIL_$Q; return 0; }
  else
    LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-mod \
      bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-q-$Q-4096.log" 2>&1 || { echo START_FAIL_$Q; return 0; }
  fi
  nohup bash $TZ3/mon3.sh "$(cat $LOG/llamacpp.pid)" 2 "$TZ3/thermal.csv" "qualityB-$Q-4096" >/dev/null 2>&1 < /dev/null &
  local MPID=$!
  python3 -I - "$TZ3" "$Q" <<'PYA'
import json, sys, datetime, urllib.request
tz3, q = sys.argv[1], sys.argv[2]
body = {"messages": [{"role": "user", "content": open("/tmp/tz3-asutp.txt", encoding="utf-8").read()}],
        "temperature": 0.1, "top_k": 50, "repeat_penalty": 1.05, "max_tokens": 4096,
        "stream": True, "stream_options": {"include_usage": True}, "cache_prompt": False}
req = urllib.request.Request("http://127.0.0.1:8081/v1/chat/completions", json.dumps(body).encode("utf-8"),
                             {"Content-Type": "application/json"})
text = []; think = []; usage = None; finish = None
with urllib.request.urlopen(req, timeout=1800) as r:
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
ans = "".join(text)
open(f"{tz3}/answers/quality_{q}_asutp4096.answer.txt", "w", encoding="utf-8").write(ans)
open(f"{tz3}/answers/quality_{q}_asutp4096.think.txt", "w", encoding="utf-8").write("".join(think))
cjk = len([c for c in ans if '\u4e00' <= c <= '\u9fff' or '\u3040' <= c <= '\u30ff'])
terms = ["ПЛК", "PLC", "DI", "DO", "AI", "AO", "датчик", "клапан", "насос", "Modbus", "OPC"]
found = [t for t in terms if t in ans]
sc = {"pass": cjk == 0 and len(ans) > 1500 and len(found) >= 8, "cjk": cjk, "len": len(ans),
      "terms_found": f"{len(found)}/{len(terms)}", "gen_n": (usage or {}).get("completion_tokens"),
      "finish": finish, "budget": 4096}
res = tz3 + "/results-quality.jsonl"
with open(res, "a", encoding="utf-8") as f:
    f.write(json.dumps({"engine": "llamacpp", "quant": q, "cfg": "specmod", "task": "ru-asutp-4096",
                        "run": 1, "ok": bool(sc["pass"]), "score": sc,
                        "ts": datetime.datetime.now().isoformat(timespec="seconds")},
                       ensure_ascii=False) + "\n")
print(f"ASUTP4096 {q}: {json.dumps(sc, ensure_ascii=False)}")
PYA
  kill $MPID 2>/dev/null
  pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4
}

asutp_run q4k0
asutp_run q4km

# --- p_split=0: точность NGRAM-MOD на длинной генерации ---
for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && break; sleep 10; done
export LLAMA_ARG_SPEC_DRAFT_P_SPLIT=0
LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-mod bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-ps0.log" 2>&1 || { echo START_FAIL_PS0; exit 3; }
nohup bash $TZ3/mon3.sh "$(cat $LOG/llamacpp.pid)" 2 "$TZ3/thermal.csv" "speedA-ps0" >/dev/null 2>&1 < /dev/null &
MPID=$!
BENCH_CFG=specmod-ps0 BENCH_TESTS="NS64" bash $TZ3/bench3.sh llamacpp http://127.0.0.1:8081/v1 1
BENCH_CFG=specmod-ps0-gen2048 BENCH_TESTS="NS64" BENCH_MAX_TOKENS=2048 bash $TZ3/bench3.sh llamacpp http://127.0.0.1:8081/v1 2
kill $MPID 2>/dev/null
pkill -f 'llama-serve[r]' 2>/dev/null
echo "=== PS0 IDENTITY ===" > "$TZ3/identity-ps0.txt"
cmp -s "$TZ3/answers/speed_llamacpp_NS64_r1_ctrl.answer.txt" "$TZ3/answers/speed_llamacpp_NS64_r1_specmod-ps0.answer.txt" \
  && echo "NS64 gen256 ps0: IDENTICAL" >> "$TZ3/identity-ps0.txt" || echo "NS64 gen256 ps0: DIFFERS" >> "$TZ3/identity-ps0.txt"
cmp -s "$TZ3/answers/speed_llamacpp_NS64_r1_ctrl-gen2048.answer.txt" "$TZ3/answers/speed_llamacpp_NS64_r1_specmod-ps0-gen2048.answer.txt" \
  && echo "NS64 gen2048 ps0 r1: IDENTICAL" >> "$TZ3/identity-ps0.txt" || echo "NS64 gen2048 ps0 r1: DIFFERS" >> "$TZ3/identity-ps0.txt"
cmp -s "$TZ3/answers/speed_llamacpp_NS64_r2_ctrl-gen2048.answer.txt" "$TZ3/answers/speed_llamacpp_NS64_r2_specmod-ps0-gen2048.answer.txt" \
  && echo "NS64 gen2048 ps0 r2: IDENTICAL" >> "$TZ3/identity-ps0.txt" || echo "NS64 gen2048 ps0 r2: DIFFERS" >> "$TZ3/identity-ps0.txt"
cat "$TZ3/identity-ps0.txt"
echo TZ3_FINAL_DONE
