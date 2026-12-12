#!/usr/bin/env bash
# mon.sh v2.1 — монитор GPU/RAM в CSV с РАЗДЕЛЬНЫМИ колонками (исправление ТЗ№2 Этап 1:
# в v1 поля nvidia-smi склеивались в одну колонку temp_gpu).
# Драйвер 620.70.06 НЕ поддерживает поля temperature.hotspot/temperature.memory (проверено
# 12.12.2026: 'Field "temperature.hotspot" is not a valid field to query') — колонки не включаются,
# факт задокументирован в отчёте (ТЗ№2 Этап 6: «если доступно» — не доступно).
# Использование: mon.sh <PID_сервера|0> <интервал_сек> <out.csv>
set -u
PID=${1:-0}; I=${2:-2}; OUT=${3:-/opt/ct128-lab/logs/gpu-mon.csv}
mkdir -p "$(dirname "$OUT")"
echo "ts,temp_gpu_c,power_w,util_pct,vram_used_mb,rss_server_mb,clocks_sm_mhz" > "$OUT"
while :; do
  IFS=',' read -r TG PW UT VR CLK <<< "$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.sm \
      --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' ')"
  R=NA
  if [ "$PID" != "0" ] && [ -d "/proc/$PID" ]; then R=$(awk '/VmRSS/{print int($2/1024)}' "/proc/$PID/status" 2>/dev/null || echo NA); fi
  echo "$(date +%H:%M:%S),${TG:-NA},${PW:-NA},${UT:-NA},${VR:-NA},${R:-NA},${CLK:-NA}" >> "$OUT"
  sleep "$I"
done
