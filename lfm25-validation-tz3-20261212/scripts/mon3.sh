#!/usr/bin/env bash
# mon3.sh — ТЗ №3: монитор в ЕДИНЫЙ thermal.csv с колонкой phase. Интервал 2 с (ТЗ).
# Использование: mon3.sh <PID|0> <интервал> <thermal.csv> <phase>
# Драйвер 620.70.06 не поддерживает temperature.hotspot/temperature.memory (проверено в ТЗ №2)
# — фиксируем отсутствие датчиков, не подменяя их температурой GPU.
set -u
PID=${1:-0}; I=${2:-2}; OUT=${3:-/opt/ct128-lab/tz3/thermal.csv}; PH=${4:-na}
mkdir -p "$(dirname "$OUT")"
[ -f "$OUT" ] || echo "ts,phase,temp_gpu_c,power_w,util_pct,vram_used_mb,rss_server_mb,clocks_sm_mhz,temp_hotspot_c,temp_memory_c" > "$OUT"
while :; do
  IFS=',' read -r TG PW UT VR CLK <<< "$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.sm \
      --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' ')"
  R=NA
  if [ "$PID" != "0" ] && [ -d "/proc/$PID" ]; then R=$(awk '/VmRSS/{print int($2/1024)}' "/proc/$PID/status" 2>/dev/null || echo NA); fi
  echo "$(date +%H:%M:%S),$PH,${TG:-NA},${PW:-NA},${UT:-NA},${VR:-NA},${R:-NA},${CLK:-NA},UNAVAILABLE,UNAVAILABLE" >> "$OUT"
  sleep "$I"
done
