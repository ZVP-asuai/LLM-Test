#!/usr/bin/env bash
# stop6.sh — ТЗ №6 §3: остановка ТОЛЬКО СВОЕГО процесса по PID-файлу (глобальные pkill исключены).
set -uo pipefail
LOG=/opt/ct128-lab/logs; PIDFILE=$LOG/tz6-llama.pid
[ -f "$PIDFILE" ] || { echo "TZ6 STOP: pid-файла нет"; exit 0; }
P=$(cat "$PIDFILE")
if kill -0 "$P" 2>/dev/null; then
  kill "$P"
  for i in $(seq 1 30); do kill -0 "$P" 2>/dev/null || break; sleep 1; done
  if kill -0 "$P" 2>/dev/null; then kill -9 "$P"; sleep 2; fi
fi
rm -f "$PIDFILE"
if kill -0 "$P" 2>/dev/null; then echo "TZ6 STOP_FAIL: процесс $P ещё жив"; exit 1; fi
echo "TZ6 STOPPED pid=$P"
