#!/usr/bin/env bash
# ctx4.sh <MODEL_TAG> [ENV...] — ТЗ №4 Этап F: контексты C8/NS32/NS64/B124/C128(заполнение 131072),
# проверка отсутствия усечения (prompt_n vs /tokenize, лог), повторное использование префикса
# (cache_prompt=true, счётчик cache_n), параллельные 2 запроса (проба --parallel 2, слоты 65536).
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
M=${1:?model tag}; shift || true
URL=http://127.0.0.1:8081/v1
RES=$TZ4/results-cache.jsonl
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
waitup() { local i; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>curl -s -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 01 && return 0
    kill -0 "$(cat $LOG/tz4-llama.pid 2>/dev/null)" 2>/dev/null || return 1
    sleep 3; done; return 2; }

waitcool
env "$@" bash $S/start4.sh > "$LOG/tz4-ctx-$M.log" 2>&1
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "CTX $M START_FAIL w$W"; exit 3; fi
nohup bash $S/mon4.sh "$(cat $LOG/tz4-llama.pid)" 2 "$TZ4/thermal.csv" "ctx-$M" >/dev/null 2>&1 < /dev/null &
MP=$!
CFG=$(echo "$*" | tr ' =' '__' | tr -d '/')

# --- C8 и C128 needle (нет усечения: prompt_n сравниваем с фактом из bench4-строки) ---
TEST="ctx-C8-$M"  CFG="$M" RUN=1 PREFIX="ctx_${M}_C8"   MAXTOK=2048 DOCFILE=$TZ4/docs/prompt-C8.txt \
  RESFILE=raw4.jsonl bash $S/bench4.sh $URL 2>&1 | tail -1 > "$LOG/tz4-ctx-C8-$M.json"
TEST="ctx-C128-$M" CFG="$M" RUN=1 PREFIX="ctx_${M}_C128" MAXTOK=2048 DOCFILE=$TZ4/docs/prompt-C128.txt \
  RESFILE=raw4.jsonl bash $S/bench4.sh $URL 2>&1 | tail -1 > "$LOG/tz4-ctx-C128-$M.json"

# --- повторное использование префикса: два одинаковых запроса C8 с cache_prompt=true ---
for R in 1 2; do
  TEST="ctx-reuse-$M" CFG="$M-cache" RUN=$R PREFIX="ctx_${M}_reuse_r$R" MAXTOK=2048 CACHEPROMPT=true \
    DOCFILE=$TZ4/docs/prompt-C8.txt RESFILE=raw4.jsonl bash $S/bench4.sh $URL 2>&1 | tail -1 >> "$LOG/tz4-ctx-reuse-$M.jsonl"
done

kill $MP 2>/dev/null
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4

# --- свод строки кэша/контекста ---
python3 -I - "$TZ4" "$M" "$RES" "$LOG" <<'PYC'
import json, sys, datetime
tz4, M, res, LOG = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
def row(f):
    try: return json.loads(open(f, encoding="utf-8").read().strip().splitlines()[-1])
    except Exception: return {}
c8 = row(f"{LOG}/tz4-ctx-C8-{M}.json"); c128 = row(f"{LOG}/tz4-ctx-C128-{M}.json")
reuse = []
try:
    reuse = [json.loads(l) for l in open(f"{LOG}/tz4-ctx-reuse-{M}.jsonl", encoding="utf-8")]
except Exception: pass
rn = [r.get("cache_n") for r in reuse]
c128_key = json.load(open(f"{tz4}/docs/answers-key-ctx.json", encoding="utf-8"))["C128"]
a128 = ""
try: a128 = open(f"{tz4}/answers/ctx_{M}_C128.answer.txt", encoding="utf-8").read()
except Exception: pass
found = sum(1 for v in c128_key["values"] if v in a128)
out = {"engine": "llamacpp", "mode": "ctx", "model": M,
       "C8": {"prompt_n": c8.get("prompt_n"), "nonempty": c8.get("nonempty"), "finish": c8.get("finish"),
              "wall_s": c8.get("wall_s"), "decode_tps": c8.get("decode_tps")},
       "C128_fill_131072": {"prompt_n": c128.get("prompt_n"), "expected_prompt_n": c128_key["prompt_n"],
              "truncated": bool(c128.get("prompt_n") and c128_key["prompt_n"] and
                                abs(c128["prompt_n"] - c128_key["prompt_n"]) > 50),
              "nonempty": c128.get("nonempty"), "finish": c128.get("finish"), "found": f"{found}/3",
              "wall_s": c128.get("wall_s")},
       "prefix_reuse_cache_n": rn, "ts": datetime.datetime.now().isoformat(timespec="seconds")}
with open(res, "a", encoding="utf-8") as f:
    f.write(json.dumps(out, ensure_ascii=False) + "\n")
print("CTX_ROW", json.dumps(out, ensure_ascii=False)[:400])
PYC

# --- параллельные 2 запроса (проба; --parallel 2 → слоты по 65536) ---
waitcool
LC_PARALLEL=2 env "$@" bash $S/start4.sh > "$LOG/tz4-ctx-par-$M.log" 2>&1
W=0; waitup || W=$?
if [ $W -eq 0 ]; then
  SLOTS=$(curl -s http://127.0.0.1:8081/props | python3 -I -c \
    "import json,sys; d=json.load(sys.stdin); print(json.dumps({'n_ctx':d.get('default_generation_settings',{}).get('n_ctx') or d.get('n_ctx'),'total':d.get('n_ctx_total')}))" 2>/dev/null)
  ( TEST="ctx-par-$M" CFG="$M-par2" RUN=1 PREFIX="ctx_${M}_par_r1" MAXTOK=2048 DOCFILE=$TZ4/docs/prompt-C8.txt \
      RESFILE=raw4.jsonl bash $S/bench4.sh $URL > "$LOG/tz4-par-r1-$M.json" 2>&1 ) &
  P1=$!
  sleep 1
  ( TEST="ctx-par-$M" CFG="$M-par2" RUN=2 PREFIX="ctx_${M}_par_r2" MAXTOK=2048 DOCFILE=$TZ4/docs/prompt-C8.txt \
      RESFILE=raw4.jsonl bash $S/bench4.sh $URL > "$LOG/tz4-par-r2-$M.json" 2>&1 ) &
  P2=$!
  wait $P1 $P2
  python3 -I - "$TZ4" "$M" "$RES" "$LOG" "$SLOTS" <<'PYP'
import json, sys, datetime
tz4, M, res, LOG, slots = sys.argv[1:6]
def row(f):
    try: return json.loads(open(f, encoding="utf-8").read().strip().splitlines()[-1])
    except Exception: return {}
r1, r2 = row(f"{LOG}/tz4-par-r1-{M}.json"), row(f"{LOG}/tz4-par-r2-{M}.json")
out = {"engine": "llamacpp", "mode": "parallel2-probe", "model": M, "slots": slots,
       "r1": {k: r1.get(k) for k in ("nonempty", "finish", "wall_s", "prompt_n")},
       "r2": {k: r2.get(k) for k in ("nonempty", "finish", "wall_s", "prompt_n")},
       "note": "проба --parallel 2: окно 131072 делится на 2 слота по 65536; не финальная конфигурация",
       "ts": datetime.datetime.now().isoformat(timespec="seconds")}
with open(res, "a", encoding="utf-8") as f:
    f.write(json.dumps(out, ensure_ascii=False) + "\n")
print("PAR_ROW", json.dumps(out, ensure_ascii=False)[:300])
PYP
else
  printf '{"engine":"llamacpp","mode":"parallel2-probe","model":"%s","status":"start_fail_w%d","ts":"%s"}\n' "$M" "$W" "$(date -Iseconds)" >> "$RES"
fi
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4
echo "CTX $M DONE"
