#!/usr/bin/env bash
# mon4.sh <PID> <INTERVAL> <CSV> <PHASE> — ТЗ №4 мониторинг (шаблон mon3.sh ТЗ №3, файл новый).
# Hotspot/Memory Junction: драйвер 620.70.06 поля отвергает — фиксируем UNAVAILABLE, не подменяем.
set -uo pipefail
PID=${1:?pid}; IV=${2:-2}; CSV=${3:?csv}; PHASE=${4:-phase}
while kill -0 "$PID" 2>/dev/null; do
  TS=$(date +%H:%M:%S)
  Q="temperature.gpu,power.draw,utilization.gpu,memory.used,temperature.hotspot,temperature.memory,clocks.sm"
  OUT=$(nvidia-smi --query-gpu=$Q --format=csv,noheader,nounits 2>/dev/null)
  T=$(echo "$OUT" | cut -d, -f1 | cut -d. -f1)
  P=$(echo "$OUT" | cut -d, -f2)
  U=$(echo "$OUT" | cut -d, -f3)
  V=$(echo "$OUT" | cut -d, -f4 | tr -d ' ')
  H=$(echo "$OUT" | cut -d, -f5)
  M=$(echo "$OUT" | cut -d, -f6)
  C=$(echo "$OUT" | cut -d, -f7 | tr -d ' ' | cut -d. -f1)
  RSS=$(ps -o rss= -p "$PID" 2>/dev/null | tr -d ' ')
  echo "$TS,$PHASE,$T,$P,$U,$V,${RSS:-NA},${C:-NA},${H:-UNAVAILABLE},${M:-UNAVAILABLE}" >> "$CSV"
  sleep "$IV"
done
