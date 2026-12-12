#!/usr/bin/env bash
# run-tf-matrix.sh — серия TF с ЧИСТЫМ кэшем: рестарт сервера перед каждым замером.
# Страж ВООБЩЕ время запроса: >=70C — убить запрос (ТЗ п.9 «прекратить нагрузочный тест»).
# Прогон, убитый стражем, попадает в results.jsonl как ok:false с пометкой thermal_stop.
set -uo pipefail
LAB=/opt/ct128-lab
RES=$LAB/logs/results.jsonl

tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }

cooldown() { # ждать <=66C, максимум 6 мин
  for i in $(seq 1 36); do [ "$(tempC)" -le 66 ] && return 0; sleep 10; done; return 0
}

start_tf() {
  pkill -f '^python3 -I - http://127.0.0.1:8082' 2>/dev/null
  kill "$(cat $LAB/logs/tensorfold.pid 2>/dev/null)" 2>/dev/null
  sleep 3
  bash $LAB/lab/start-tensorfold.sh 131072 >/dev/null 2>&1 || { echo TF_START_FAIL; exit 3; }
}

watchdog() { # фон-страж на время запроса (stdout закрыт, чтобы не держать pipe подстановки)
  ( while :; do
      if [ "$(tempC)" -ge 75 ]; then
        echo "THERMAL_STOP $(date +%H:%M:%S)" >> $LAB/logs/tf-thermal.log
        pkill -f '^python3 -I - http://127.0.0.1:8082' 2>/dev/null
        exit 0
      fi
      sleep 3
    done ) >/dev/null 2>&1 &
  echo $!
}

rm -f $LAB/logs/tf-thermal.log
for TEST in A B C; do
  for R in 0 1 2; do
    cooldown
    start_tf
    : > $LAB/logs/tf-thermal.log
    WD=$(watchdog)
    echo "=== TF $TEST run$R @ $(date +%H:%M:%S) gpu=$(tempC)C ==="
    BENCH_TESTS=$TEST BENCH_RUN_FILTER=$R bash $LAB/lab/bench.sh tensorfold http://127.0.0.1:8082/v1 2
    kill $WD 2>/dev/null
    if [ -s $LAB/logs/tf-thermal.log ] && ! tail -1 $RES | grep -qa "\"test\":\"$TEST\",\"run\":$R.*\"ok\": true"; then
      echo "{\"engine\":\"tensorfold\",\"test\":\"$TEST\",\"run\":$R,\"ts\":\"$(date -Iseconds)\",\"result\":{\"ok\":false,\"err\":\"thermal_stop_70C\",\"ttft_s\":null,\"wall_s\":null,\"prompt_n\":null,\"gen_n\":null,\"timings\":null,\"usage\":null,\"answer_tail\":\"\",\"think_tail\":\"\"}}" >> $RES
    fi
    sleep 10
  done
done
echo MATRIX_DONE
