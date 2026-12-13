#!/usr/bin/env bash
# start6.sh — ТЗ №6 §3 (исправление start-final.sh): запуск ОКОНЧАТЕЛЬНОЙ конфигурации §2
# БЕЗ глобального pkill — управление только СВОИМ процессом через PID-файл.
# Если порт занят чужим процессом — отказ (чужие процессы не трогаем).
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs
PIDFILE=$LOG/tz6-llama.pid
MODEL=/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf
PORT=8081
if curl -sf -m 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
  echo "TZ6 START_REFUSED: порт $PORT уже обслуживается (глобальный pkill запрещён §3)"; exit 4
fi
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "TZ6 ALREADY_RUNNING pid=$(cat "$PIDFILE")"; exit 0
fi
rm -f "$PIDFILE"
ARGS=( -m "$MODEL" -ngl 99 -c 131072 -fa on -b 4096 -ub 4096
       -ctk f16 -ctv f16 --parallel 1 --load-mode mlock --fit off
       --cache-ram 8192 --ctx-checkpoints 32 --checkpoint-min-step 8192 --cache-idle-slots
       --host 127.0.0.1 --port "$PORT" )
echo "TZ6_ARGS ${ARGS[*]}"
nohup "$LAB/llamacpp/llama-server" "${ARGS[@]}" > "$LOG/tz6-llama.log" 2>&1 < /dev/null &
echo $! > "$PIDFILE"
echo "TZ6_STARTED pid=$(cat "$PIDFILE")"
