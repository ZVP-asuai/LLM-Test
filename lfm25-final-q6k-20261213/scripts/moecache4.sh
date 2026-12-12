#!/usr/bin/env bash
# moecache4.sh <NCMOE> — ТЗ №4 Этап C: Expert Cache на лучшей конфигурации Q6_K.
# Размеры 512/1024/2048 MiB (share 0), затем на лучшем размере share 0.5/0.95,
# затем LLAMA_MOE_CACHE_IN_GRAPH=0 проба (верификация in-graph пути по дельте времени).
# Каждый старт: холодный прогон (1-й запрос) + тёплый (повтор того же запроса в процессе).
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
Q6K=/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf
NS64=/opt/ct128-lab/tz3/docs/prompt-NS64.txt
NCMOE=${1:?ncmoe}
RES=$TZ4/results-cache.jsonl
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
waitup() { local i; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>curl -s -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 01 && return 0
    kill -0 "$(cat $LOG/tz4-llama.pid 2>/dev/null)" 2>/dev/null || return 1
    sleep 3; done; return 2; }

run2() { # run2 <TAG> [EXTRA_ENV] — холодный + тёплый прогон NS64, 2 строки в results-cache.jsonl
  local TAG=$1; shift
  OUT=$(TEST="moe-$TAG" CFG="q6k-ncmoe$NCMOE-$TAG" RUN=1 PREFIX="moe_${TAG}_cold" MAXTOK=2048 \
        DOCFILE=$NS64 bash $S/bench4.sh http://127.0.0.1:8081/v1 2>&1 | tail -1)
  echo "$OUT" > "$LOG/tz4-moe-$TAG-cold.json"
  OUT=$(TEST="moe-$TAG" CFG="q6k-ncmoe$NCMOE-$TAG" RUN=2 PREFIX="moe_${TAG}_warm" MAXTOK=2048 \
        DOCFILE=$NS64 bash $S/bench4.sh http://127.0.0.1:8081/v1 2>&1 | tail -1)
  echo "$OUT" > "$LOG/tz4-moe-$TAG-warm.json"
}

if [ "${SKIP_SIZES:-0}" != "1" ]; then
for MIB in 512 1024 2048; do
  waitcool
  T0=$(date +%s)
  LC_MODEL=$Q6K LC_NCMOE=$NCMOE LC_MOE_MIB=$MIB bash $S/start4.sh > "$LOG/tz4-moe-$MIB.log" 2>&1
  W=0; waitup || W=$?
  if [ $W -ne 0 ]; then
    printf '{"engine":"llamacpp","mode":"moe-cache","mib":%d,"share":0,"status":"start_fail_w%d","ts":"%s"}\n' \
      "$MIB" "$W" "$(date -Iseconds)" >> "$RES"
    echo "MOE $MIB START_FAIL w$W"; pkill -f 'llama-serve[r]'; sleep 3; continue
  fi
  LOADS=$(( $(date +%s) - T0 ))
  nohup bash $S/mon4.sh "$(cat $LOG/tz4-llama.pid)" 2 "$TZ4/thermal.csv" "moe-$MIB" >/dev/null 2>&1 < /dev/null &
  MP=$!
  run2 "m$MIB"
  kill $MP 2>/dev/null
  C=$(python3 -I -c "import json;d=json.load(open('$LOG/tz4-moe-m$MIB-cold.json'));print(d.get('wall_s'),d.get('nonempty'),d.get('finish'))")
  W2=$(python3 -I -c "import json;d=json.load(open('$LOG/tz4-moe-m$MIB-warm.json'));print(d.get('wall_s'),d.get('nonempty'),d.get('finish'))")
  printf '{"engine":"llamacpp","mode":"moe-cache","mib":%d,"share":0,"load_s":%d,"cold":{"wall_s":%s},"warm":{"wall_s":%s},"ts":"%s"}\n' \
    "$MIB" "$LOADS" $C $W2 "$(date -Iseconds)" > "$LOG/tz4-moe-row-$MIB.json"
  cat "$LOG/tz4-moe-row-$MIB.json" >> "$RES"
  echo "MOE mib=$MIB load=${LOADS}s cold=$C warm=$W2"
  pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4
done
fi

# --- share на лучшем размере (передаётся вторым аргументом) ---
BESTMIB=${2:-}
for SH in 0.5 0.95; do
  [ -z "$BESTMIB" ] && break
  waitcool
  T0=$(date +%s)
  LC_MODEL=$Q6K LC_NCMOE=$NCMOE LC_MOE_MIB=$BESTMIB LC_MOE_SHARE=$SH bash $S/start4.sh > "$LOG/tz4-moe-sh$SH.log" 2>&1
  W=0; waitup || W=$?
  if [ $W -ne 0 ]; then
    printf '{"engine":"llamacpp","mode":"moe-cache","mib":%d,"share":%s,"status":"start_fail_w%d","ts":"%s"}\n' \
      "$BESTMIB" "$SH" "$W" "$(date -Iseconds)" >> "$RES"; echo "MOE sh=$SH START_FAIL"; continue
  fi
  LOADS=$(( $(date +%s) - T0 ))
  nohup bash $S/mon4.sh "$(cat $LOG/tz4-llama.pid)" 2 "$TZ4/thermal.csv" "moe-sh$SH" >/dev/null 2>&1 < /dev/null &
  MP=$!
  run2 "sh$SH"
  kill $MP 2>/dev/null
  C=$(python3 -I -c "import json;d=json.load(open('$LOG/tz4-moe-sh$SH-cold.json'));print(d.get('wall_s'),d.get('nonempty'),d.get('finish'))")
  W2=$(python3 -I -c "import json;d=json.load(open('$LOG/tz4-moe-sh$SH-warm.json'));print(d.get('wall_s'),d.get('nonempty'),d.get('finish'))")
  printf '{"engine":"llamacpp","mode":"moe-cache","mib":%d,"share":%s,"load_s":%d,"cold":{"wall_s":%s},"warm":{"wall_s":%s},"ts":"%s"}\n' \
    "$BESTMIB" "$SH" "$LOADS" $C $W2 "$(date -Iseconds)" >> "$RES"
  echo "MOE mib=$BESTMIB share=$SH load=${LOADS}s cold=$C warm=$W2"
  pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4
done

# --- верификация in-graph пути: LLAMA_MOE_CACHE_IN_GRAPH=0 на share=0 базовом размере ---
if [ -n "$BESTMIB" ]; then
  waitcool
  LC_MODEL=$Q6K LC_NCMOE=$NCMOE LC_MOE_MIB=$BESTMIB LC_ENV="LLAMA_MOE_CACHE_IN_GRAPH=0" \
    bash $S/start4.sh > "$LOG/tz4-moe-nog.log" 2>&1
  W=0; waitup || W=$?
  if [ $W -eq 0 ]; then
    nohup bash $S/mon4.sh "$(cat $LOG/tz4-llama.pid)" 2 "$TZ4/thermal.csv" "moe-nog" >/dev/null 2>&1 < /dev/null &
    MP=$!
    run2 "nog"
    kill $MP 2>/dev/null
    C=$(python3 -I -c "import json;d=json.load(open('$LOG/tz4-moe-nog-cold.json'));print(d.get('wall_s'),d.get('decode_tps'))")
    W2=$(python3 -I -c "import json;d=json.load(open('$LOG/tz4-moe-nog-warm.json'));print(d.get('wall_s'),d.get('decode_tps'))")
    printf '{"engine":"llamacpp","mode":"moe-cache-in-graph-off-probe","mib":%d,"share":0,"cold":{"wall_decode":%s},"warm":{"wall_decode":%s},"note":"сравнить с moe-m$BESTMIB: дельта = вклад in-graph пути","ts":"%s"}\n' \
      "$BESTMIB" $C $W2 "$(date -Iseconds)" >> "$RES"
    echo "MOE NOG probe: cold=$C warm=$W2"
  else
    printf '{"engine":"llamacpp","mode":"moe-cache-in-graph-off-probe","status":"start_fail_w%d","ts":"%s"}\n' "$W" "$(date -Iseconds)" >> "$RES"
  fi
  pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4
fi
echo MOE_CACHE_DONE
