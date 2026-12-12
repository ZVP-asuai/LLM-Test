#!/usr/bin/env bash
# mon.sh — выполняется ВНУТРИ CT128. Монитор GPU/RAM процесс в CSV.
# Использование: mon.sh <PID_сервера|0> <интервал_сек> <out.csv>
set -u
PID=${1:-0}; I=${2:-2}; OUT=${3:-/opt/ct128-lab/logs/gpu-mon.csv}
mkdir -p "$(dirname "$OUT")"
[ -f "$OUT" ] || echo "ts,temp_gpu,power_w,util_pct,vram_used_mb,rss_server_mb,clocks_sm" > "$OUT"
while :; do
  G=$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.sm \
      --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' ' | tr ',' ' ')
  R=NA
  if [ "$PID" != "0" ] && [ -d "/proc/$PID" ]; then R=$(awk '/VmRSS/{print int($2/1024)}' "/proc/$PID/status" 2>/dev/null || echo NA); fi
  echo "$(date +%H:%M:%S),$G,$R" >> "$OUT"
  sleep "$I"
done
