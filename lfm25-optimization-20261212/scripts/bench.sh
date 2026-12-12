#!/usr/bin/env bash
# bench.sh v2 — выполняется ВНУТРИ CT128. Контрольные испытания A/B/C (стрим, TTFT по первому чанку).
# Использование: bench.sh <ENGINE_TAG> <URL> [RUNS=2]
# Новое в v2 (ТЗ№2): поле "cfg" (BENCH_CFG), max_tokens через BENCH_MAX_TOKENS (по умолч. 256),
# полный текст ответа/размышлений сохраняется в logs/answers/<engine>_<T>_r<R>_<cfg>.{answer,think}.txt
# Тело запроса передаётся через временный файл (argv лимитирован 128 КБ).
set -uo pipefail
ENGINE=$1; URL=$2; RUNS=${3:-2}
CFG=${BENCH_CFG:-base}; MAXTOK=${BENCH_MAX_TOKENS:-256}
LOG=/opt/ct128-lab/logs; PROMPTS=$LOG/prompts; mkdir -p "$LOG" "$PROMPTS" "$LOG/answers"
RES=$LOG/results.jsonl
BODYF=$(mktemp /tmp/bench-body.XXXX.json)

run_once() { # run_once <body_file> <answer_prefix>
python3 -I - "$URL" "$1" "$2" <<'PYEOF'
import json, sys, time, urllib.request
url, body, outp = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), sys.argv[3]
body["stream"] = True
if "stream_options" not in body:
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
                piece = d.get("content")
                if piece:
                    if ttft is None: ttft = time.time() - t0
                    text.append(piece)
                rpiece = d.get("reasoning_content")
                if rpiece:
                    if ttft is None: ttft = time.time() - t0
                    think.append(rpiece)
except Exception as e:
    err = str(e)[:300]
if outp and err is None:
    try:
        open(outp + ".answer.txt", "w", encoding="utf-8").write("".join(text))
        open(outp + ".think.txt", "w", encoding="utf-8").write("".join(think))
    except Exception: pass
print(json.dumps({"ok": err is None, "err": err, "ttft_s": ttft, "wall_s": time.time() - t0,
                  "prompt_n": (usage or {}).get("prompt_tokens") or (timings or {}).get("prompt_n"),
                  "gen_n": (usage or {}).get("completion_tokens") or (timings or {}).get("predicted_n"),
                  "timings": timings, "usage": usage,
                  "answer_tail": "".join(text)[-200:], "think_tail": "".join(think)[-200:]},
                 ensure_ascii=False))
PYEOF
}

for T in ${BENCH_TESTS:-A B C}; do
  PF="$PROMPTS/prompt-$T.txt"
  [ -f "$PF" ] || { echo "нет $PF — сначала make-prompt.py"; exit 2; }
  for R in $(seq 0 "$RUNS"); do  # R=0 прогревочный
    if [ -n "${BENCH_RUN_FILTER:-}" ] && [ "$R" != "$BENCH_RUN_FILTER" ]; then continue; fi
    python3 -I - "$PF" "$BODYF" "$MAXTOK" <<'PYJ'
import json, sys
body = {"messages": [{"role": "user", "content": open(sys.argv[1], encoding="utf-8").read()}],
        "max_tokens": int(sys.argv[3]), "temperature": 0, "cache_prompt": False}
json.dump(body, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
PYJ
    echo "[$ENGINE/$CFG $T run$R] $(date +%H:%M:%S) запрос..."
    OUT=$(run_once "$BODYF" "$LOG/answers/${ENGINE}_${T}_r${R}_${CFG}")
    echo "{\"engine\":\"$ENGINE\",\"cfg\":\"$CFG\",\"test\":\"$T\",\"run\":$R,\"ts\":\"$(date -Iseconds)\",\"result\":$OUT}" >> "$RES"
    echo "$OUT" | head -c 400; echo
  done
done
rm -f "$BODYF"
echo "== bench DONE =="
