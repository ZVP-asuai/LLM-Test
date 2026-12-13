#!/usr/bin/env bash
# e5.sh — ТЗ №5 этап E: параллельные запросы. parallel 2 (слоты) и unified KV — отдельные конфигурации;
# основной режим parallel 1 с полным контекстом сохраняется (§8).
# Строки → results-parallel.jsonl; слоты → logs/tz5-slots-e-*.json.
set -uo pipefail
TZ5=/opt/ct128-lab/tz5; LOG=/opt/ct128-lab/logs; S=$TZ5/scripts
TZ3D=/opt/ct128-lab/tz3/docs
NS32=$TZ3D/prompt-NS32.txt; B32=$TZ3D/prompt-B32.txt
URL=http://127.0.0.1:8081/v1
waitup() { local i; sleep 5; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }
run_par() { # run_par <TAG> [ENV...]
  local TAG=$1; shift
  echo "TZ5_E $TAG START $(date -Iseconds)"
  env "$@" bash $S/start5.sh > $LOG/tz5-e-$TAG-start.log 2>&1
  local W=0; waitup || W=$?
  if [ $W -ne 0 ]; then echo "TZ5_E $TAG START_FAIL w$W"; pkill -f 'llama-serve[r]' 2>/dev/null; return 0; fi
  curl -s http://127.0.0.1:8081/props | python3 -I -c "import json,sys;d=json.load(sys.stdin);g=d['default_generation_settings'];print('TZ5_E $TAG n_ctx_total',g['n_ctx'],'n_ctx_slot',g.get('n_ctx_slot'))" 2>/dev/null
  curl -s http://127.0.0.1:8081/slots > "$LOG/tz5-slots-e-$TAG.json" 2>/dev/null
  nohup bash $S/mon5.sh "$(cat $LOG/tz5-llama.pid)" 2 "$TZ5/thermal.csv" "E-$TAG" >/dev/null 2>&1 < /dev/null &
  local MOP=$!
  python3 -I $S/cache5.py $URL $TZ5 par2 $NS32 $B32 "32K-$TAG" >> $TZ5/results-parallel.jsonl 2>> $LOG/tz5-e-err.log
  echo "TZ5_E $TAG VRAM_MB $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)"
  kill $MOP 2>/dev/null
  pkill -f 'llama-serve[r]' 2>/dev/null; sleep 3
}
run_par split       # --parallel 2, флаги кэша по умолчанию
run_par unified     # --parallel 2 + --kv-unified (общий пул KV)
echo TZ5_E_DONE
