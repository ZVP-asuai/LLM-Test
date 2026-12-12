#!/usr/bin/env bash
# run-lc-matrix2.sh — ТЗ№2 Этап 2: скрининг конфигов llama.cpp (тесты A+B, прогрев+2 замера).
# Серии: ctrl b2048/ub2048 f16 | ub1024 | ub512 | ngram-simple | ngram-mod | kv-q8 (все -fa on, temp 0).
# Серия ТЗ№1 архивируется в results-lfm25-engines-20261212.jsonl (без изменений содержимого).
# Термостраж 75C (указание владельца): перед прогоном ждать <=68C, при >=75C убить запрос+сервер.
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs; RES=$LOG/results.jsonl
[ -f "$RES" ] && mv "$RES" "$LOG/results-lfm25-engines-20261212.jsonl"
mkdir -p "$LOG/answers"

tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 18); do [ "$(tempC)" -le 68 ] && return 0; sleep 10; done; }
watchdog() { # stdout/stderr закрыты, чтобы подстановка не висла (урок ТЗ№1)
  ( while :; do
      if [ "$(tempC)" -ge 75 ]; then
        echo "THERMAL_STOP $(date +%H:%M:%S)" >> $LOG/thermal.log
        pkill -f '^python3 -I - http://127.0.0.1:8081' 2>/dev/null
        pkill -f 'bin/llama-server' 2>/dev/null
        exit 0
      fi
      sleep 3
    done ) >/dev/null 2>&1 &
  echo $!
}

run_cfg() { # run_cfg <CFG_LABEL> <ENV_ПЕРЕМЕННЫЕ...>
  local CFG=$1; shift
  echo "=== CFG $CFG start $(date +%H:%M:%S) gpu=$(tempC)C ==="
  waitcool
  env "$@" bash $LAB/lab/start-llamacpp.sh f16 > $LOG/start-$CFG.log 2>&1 || { echo "START_FAIL_$CFG"; return 0; }
  local SPID MPID WD
  SPID=$(cat $LAB/logs/llamacpp.pid)
  nohup bash $LAB/lab/mon.sh "$SPID" 2 "$LOG/mon-lc-$CFG.csv" >/dev/null 2>&1 < /dev/null &
  MPID=$!
  WD=$(watchdog)
  BENCH_CFG=$CFG BENCH_TESTS="A B" bash $LAB/lab/bench.sh llamacpp http://127.0.0.1:8081/v1 2
  kill $WD 2>/dev/null
  echo "--- $CFG $(date -Iseconds) ---" >> $LOG/spec-stats.txt
  grep -aiE 'draft|accept|spec' $LOG/llamacpp-server.log | tail -15 >> $LOG/spec-stats.txt
  pkill -f 'bin/llama-server' 2>/dev/null; kill $MPID 2>/dev/null
  sleep 3
}

run_cfg ctrl         LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=none
run_cfg ub1024       LC_B=2048 LC_UB=1024 LC_KV=f16 LC_SPEC=none
run_cfg ub512        LC_B=2048 LC_UB=512  LC_KV=f16 LC_SPEC=none
run_cfg ngram-simple LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-simple
run_cfg ngram-mod    LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-mod
run_cfg kv-q8        LC_B=2048 LC_UB=2048 LC_KV=q8_0 LC_SPEC=none

echo "=== GREEDY IDENTITY (A run2 vs ctrl) ==="
CTRL="$LOG/answers/llamacpp_A_r2_ctrl.answer.txt"
for C in ub1024 ub512 ngram-simple ngram-mod kv-q8; do
  if cmp -s "$CTRL" "$LOG/answers/llamacpp_A_r2_$C.answer.txt"; then
    echo "$C: IDENTICAL"
  else
    echo "$C: DIFFERS ($(wc -c < "$LOG/answers/llamacpp_A_r2_$C.answer.txt" 2>/dev/null || echo 0) vs $(wc -c < "$CTRL" 2>/dev/null || echo 0) bytes)"
  fi
done
echo LC_MATRIX2_DONE
