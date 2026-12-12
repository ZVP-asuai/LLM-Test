#!/usr/bin/env bash
# run-speedA.sh — ТЗ №3 Этап A: CTRL vs NGRAM-MOD на NS32/NS64/NS124 (прогрев+3, gen 256),
# плюс NS64 gen 2048 (прогрев+2). Лимит 70C: страж убивает нагрузку, серия прекращается;
# перед серией ожидание <=65C. Корректность: побайтное сравнение ответов CTRL vs NGRAM-MOD.
set -uo pipefail
TZ3=/opt/ct128-lab/tz3; LAB=/opt/ct128-lab; LOG=$LAB/logs
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
watchdog() { # >=70C: убить запрос и сервер, пометить thermal_stop (безопасные якоря)
  ( while :; do
      if [ "$(tempC)" -ge 70 ]; then
        echo "$(date +%H:%M:%S) THERMAL_STOP_SPEEDA" >> "$TZ3/thermal-stops.log"
        pkill -f '^python3 -I - http://127.0.0.1:8081' 2>/dev/null
        pkill -f 'llama-serve[r]' 2>/dev/null
        exit 0
      fi
      sleep 2
    done ) >/dev/null 2>&1 &
  echo $!
}

run_cfg() { # run_cfg <CFG> <LC_SPEC>
  local CFG=$1 SPEC=$2
  waitcool
  echo "=== CFG $CFG $(date +%H:%M:%S) gpu=$(tempC)C ==="
  LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=$SPEC bash $LAB/lab/start-llamacpp.sh f16 > "$LOG/start-tz3-$CFG.log" 2>&1 \
    || { echo "START_FAIL_$CFG"; return 0; }
  local SPID MPID WD
  SPID=$(cat $LAB/logs/llamacpp.pid)
  nohup bash $TZ3/mon3.sh "$SPID" 2 "$TZ3/thermal.csv" "speedA-$CFG" >/dev/null 2>&1 < /dev/null &
  MPID=$!
  WD=$(watchdog)
  BENCH_CFG=$CFG BENCH_TESTS="NS32 NS64 NS124" bash $TZ3/bench3.sh llamacpp http://127.0.0.1:8081/v1 3
  if [ -s "$TZ3/thermal-stops.log" ] && tail -1 "$TZ3/thermal-stops.log" | grep -qa THERMAL_STOP_SPEEDA; then
    echo "ABORT_THERMAL"; kill $WD 2>/dev/null; kill $MPID 2>/dev/null; exit 4
  fi
  BENCH_CFG=$CFG-gen2048 BENCH_TESTS="NS64" BENCH_MAX_TOKENS=2048 bash $TZ3/bench3.sh llamacpp http://127.0.0.1:8081/v1 2
  kill $WD 2>/dev/null; kill $MPID 2>/dev/null
  if [ "$CFG" = specmod ]; then
    echo "--- ngram-mod acceptance $(date -Iseconds) ---" >> "$TZ3/specmod-acceptance.txt"
    grep -a 'draft acceptance' "$LOG/llamacpp-server.log" | tail -30 >> "$TZ3/specmod-acceptance.txt"
  fi
  pkill -f 'llama-serve[r]' 2>/dev/null
  sleep 4
}

run_cfg ctrl none
run_cfg specmod ngram-mod

echo "=== IDENTITY CHECK (измерительные r3, полные ответы) ===" > "$TZ3/identity-check.txt"
for T in NS32 NS64 NS124; do
  if cmp -s "$TZ3/answers/speed_llamacpp_${T}_r3_ctrl.answer.txt" "$TZ3/answers/speed_llamacpp_${T}_r3_specmod.answer.txt"; then
    echo "$T: IDENTICAL" >> "$TZ3/identity-check.txt"; echo "$T: IDENTICAL"
  else
    echo "$T: DIFFERS" >> "$TZ3/identity-check.txt"; echo "$T: DIFFERS"
  fi
done
echo SPEEDA_DONE
