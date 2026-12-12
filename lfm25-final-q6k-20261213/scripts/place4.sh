#!/usr/bin/env bash
# place4.sh — ТЗ №4 Этап B: последовательное размещение Q6_K B0..B4 (--n-cpu-moe 0/4/6/8/10),
# по 1 промежуточному прогону NS64 (бюджет 2048). Цель: резерв VRAM 1–2 ГиБ под нагрузкой.
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
Q6K=/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf
NS64=/opt/ct128-lab/tz3/docs/prompt-NS64.txt
RES=$TZ4/results-memory.jsonl
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
waitup() { local i; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>curl -s -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 01 && return 0
    kill -0 "$(cat $LOG/tz4-llama.pid 2>/dev/null)" 2>/dev/null || return 1
    sleep 3; done; return 2; }
memsnap() { echo "$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | tr -d ' ') $(free -m | awk '/Mem:/{print $3}')"; }
mkdir -p $TZ4/answers
for N in 0 4 6 8 10; do
  waitcool
  T0=$(date +%s)
  LC_MODEL=$Q6K LC_NCMOE=$N bash $S/start4.sh > "$LOG/tz4-place-B$N.log" 2>&1
  W=0; waitup || W=$?
  if [ $W -ne 0 ]; then
    T=$(( $(date +%s) - T0 ))
    tail -5 "$LOG/tz4-llama.log" > "$LOG/tz4-place-B$N-err.txt" 2>/dev/null
    printf '{"variant":"B%d","ncmoe":%d,"status":"start_fail_w%d","load_s":%d,"ts":"%s"}\n' \
      "$N" "$N" "$W" "$T" "$(date -Iseconds)" >> "$RES"
    echo "PLACE B$N: START_FAIL w$W (${T}s) $(tail -1 "$LOG/tz4-llama.log" 2>/dev/null | head -c 150)"
    pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4; continue
  fi
  LOADS=$(( $(date +%s) - T0 ))
  NCTX=$(curl -s http://127.0.0.1:8081/props | python3 -I -c \
    "import json,sys; d=json.load(sys.stdin); g=d.get('default_generation_settings',{}); print(g.get('n_ctx') or d.get('n_ctx'))" 2>/dev/null)
  read VR1 RA1 <<< "$(memsnap)"
  nohup bash $S/mon4.sh "$(cat $LOG/tz4-llama.pid)" 2 "$TZ4/thermal.csv" "place-B$N" >/dev/null 2>&1 < /dev/null &
  MP=$!
  OUT=$(TEST="place-B$N" CFG="q6k-ncmoe$N" RUN=1 PREFIX="place_B${N}_NS64" MAXTOK=2048 \
        DOCFILE=$NS64 bash $S/bench4.sh http://127.0.0.1:8081/v1 2>&1 | tail -1)
  read VR2 RA2 <<< "$(memsnap)"
  kill $MP 2>/dev/null
  echo "$OUT" > "$LOG/tz4-place-B$N-row.json"
  printf '{"variant":"B%d","ncmoe":%d,"status":"ok","load_s":%d,"n_ctx":%s,"vram_after_load_mib":%s,"vram_after_gen_mib":%s,"ram_used_mib":%s,"row":%s,"ts":"%s"}\n' \
    "$N" "$N" "$LOADS" "${NCTX:-NA}" "$VR1" "$VR2" "$RA2" "$OUT" "$(date -Iseconds)" >> "$RES"
  echo "PLACE B$N ok load=${LOADS}s n_ctx=$NCTX vram_load=$VR1 vram_gen=$VR2 ram=$RA2"
  pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4
done
echo PLACE_B_DONE
