#!/usr/bin/env bash
# /opt/llamacpp/bin/mon-llamacpp.sh — ТЗ №6 §8: непрерывная регистрация температуры/мощности/
# VRAM/загрузки GPU в /var/log/llamacpp/thermal.csv (интервал 10 с). Исправленная схема ТЗ №5:
# основные поля — отдельным запросом только из поддерживаемых; hotspot/memory — best-effort
# отдельным запросом (драйвер 620.70.06 их отвергает, в ТЗ №5 из-за объединённого запроса
# терялись ВСЕ поля строки).
set -u
mkdir -p /var/log/llamacpp
CSV=/var/log/llamacpp/thermal.csv
[ -f "$CSV" ] || echo "time,temp_gpu_c,power_w,util_pct,vram_mib,clocks_sm,temp_hotspot,temp_memory" >> "$CSV"
while true; do
  TS=$(date +%FT%T)
  OUT=$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.sm --format=csv,noheader,nounits 2>/dev/null)
  if echo "$OUT" | grep -qE '^[0-9]'; then
    T=$(echo "$OUT" | cut -d, -f1 | cut -d. -f1)
    P=$(echo "$OUT" | cut -d, -f2 | tr -d ' ')
    U=$(echo "$OUT" | cut -d, -f3 | tr -d ' ')
    V=$(echo "$OUT" | cut -d, -f4 | tr -d ' ')
    C=$(echo "$OUT" | cut -d, -f5 | tr -d ' ' | cut -d. -f1)
  else
    T=NA; P=NA; U=NA; V=NA; C=NA
  fi
  HWO=$(nvidia-smi --query-gpu=temperature.hotspot,temperature.memory --format=csv,noheader,nounits 2>/dev/null)
  if echo "$HWO" | grep -qE '^[0-9]'; then
    H=$(echo "$HWO" | cut -d, -f1 | cut -d. -f1); M=$(echo "$HWO" | cut -d, -f2 | cut -d. -f1)
  else
    H=UNAVAILABLE; M=UNAVAILABLE
  fi
  echo "$TS,$T,$P,$U,$V,$C,$H,$M" >> "$CSV"
  sleep 10
done
