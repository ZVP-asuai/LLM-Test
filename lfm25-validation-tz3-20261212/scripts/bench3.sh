#!/usr/bin/env bash
# bench3.sh — ТЗ №3 Этап A: измерения скорости. Прогрев run0 + измерительные 1..RUNS.
# cache_prompt=false, temp 0; снапшот GPU после каждого прогона; полный текст ответа в answers/.
# Использование: bench3.sh <ENGINE> <URL> <RUNS>   (env: BENCH_TESTS, BENCH_CFG, BENCH_MAX_TOKENS)
set -uo pipefail
ENGINE=$1; URL=$2; RUNS=${3:-3}
TZ3=/opt/ct128-lab/tz3
RES=${BENCH_RES:-$TZ3/results-speed.jsonl}
PROMPTS=${BENCH_PROMPTS:-$TZ3/docs}
CFG=${BENCH_CFG:-ctrl}; MAXTOK=${BENCH_MAX_TOKENS:-256}
mkdir -p "$TZ3/answers"
BODYF=$(mktemp /tmp/tz3-body.XXXX.json)

run_once() { # run_once <body_file> <answer_prefix>
python3 -I - "$URL" "$1" "$2" <<'PYEOF'
import json, sys, time, urllib.request
url, body, outp = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), sys.argv[3]
body["stream"] = True
body["stream_options"] = {"include_usage": True}
req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode("utf-8"),
                             {"Content-Type": "application/json"})
t0 = time.time(); ttft = None; text = []; think = []; timings = None; usage = None; err = None
try:
    with urllib.request.urlopen(req, timeout=7200) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            try: obj = json.loads(line[6:])
            except Exception: continue
            if isinstance(obj.get("timings"), dict): timings = obj["timings"]
            if isinstance(obj.get("usage"), dict): usage = obj["usage"]
            for ch in (obj.get("choices") or []):
                d = ch.get("delta") or {}
                if d.get("content"):
                    if ttft is None: ttft = time.time() - t0
                    text.append(d["content"])
                if d.get("reasoning_content"):
                    if ttft is None: ttft = time.time() - t0
                    think.append(d["reasoning_content"])
except Exception as e:
    err = str(e)[:300]
ans = "".join(text)
if err is None and outp:
    open(outp + ".answer.txt", "w", encoding="utf-8").write(ans)
    open(outp + ".think.txt", "w", encoding="utf-8").write("".join(think))
print(json.dumps({"ok": err is None, "err": err, "ttft_s": ttft, "wall_s": time.time() - t0,
                  "prompt_n": (usage or {}).get("prompt_tokens") or (timings or {}).get("prompt_n"),
                  "gen_n": (usage or {}).get("completion_tokens") or (timings or {}).get("predicted_n"),
                  "cache_n": (timings or {}).get("cache_n"),
                  "timings": timings, "usage": usage,
                  "answer_tail": ans[-200:], "think_tail": "".join(think)[-200:]},
                 ensure_ascii=False))
PYEOF
}

for T in ${BENCH_TESTS:-NS32 NS64 NS124}; do
  PF="$PROMPTS/prompt-$T.txt"
  [ -f "$PF" ] || { echo "нет $PF — сначала make-tz3-docs.py"; exit 2; }
  for R in $(seq 0 "$RUNS"); do  # R=0 прогревочный
    if [ -n "${BENCH_RUN_FILTER:-}" ] && [ "$R" != "$BENCH_RUN_FILTER" ]; then continue; fi
    python3 -I - "$PF" "$BODYF" "$MAXTOK" <<'PYJ'
import json, sys
body = {"messages": [{"role": "user", "content": open(sys.argv[1], encoding="utf-8").read()}],
        "max_tokens": int(sys.argv[3]), "temperature": 0, "cache_prompt": False}
json.dump(body, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
PYJ
    echo "[$ENGINE/$CFG $T run$R] $(date +%H:%M:%S) запрос..."
    OUT=$(run_once "$BODYF" "$TZ3/answers/speed_${ENGINE}_${T}_r${R}_${CFG}")
    SNAP=$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.sm \
        --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' ' | tr ',' ';')
    echo "{\"engine\":\"$ENGINE\",\"cfg\":\"$CFG\",\"test\":\"$T\",\"run\":$R,\"max_tokens\":$MAXTOK,\"ts\":\"$(date -Iseconds)\",\"gpu\":\"$SNAP\",\"result\":$OUT}" >> "$RES"
    echo "$OUT" | head -c 300; echo
  done
done
rm -f "$BODYF"
echo "== bench3 DONE =="
