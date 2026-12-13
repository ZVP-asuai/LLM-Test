#!/usr/bin/env bash
# mon6.sh <PID> <INTERVAL> <CSV> <PHASE> — ТЗ №6 (исправление дефекта ТЗ №5, §3):
# непрерывная регистрация temperature.gpu / power.draw / utilization.gpu / memory.used / clocks.sm
# ОСНОВНЫМ запросом только из поддерживаемых полей; НЕдоступные датчики hotspot и
# memory junction опрашиваются ОТДЕЛЬНЫМ best-effort запросом — отказ драйвера 620.70.06
# на этих полях больше не уничтожает основную строку (в ТЗ №5 из-за этого power/temp в CSV пусты).
set -uo pipefail
PID=${1:?pid}; IV=${2:-2}; CSV=${3:?csv}; PHASE=${4:-phase}
while kill -0 "$PID" 2>/dev/null; do
  TS=$(date +%H:%M:%S)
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
  RSS=$(ps -o rss= -p "$PID" 2>/dev/null | tr -d ' ')
  echo "$TS,$PHASE,$T,$P,$U,$V,${RSS:-NA},${C:-NA},${H:-UNAVAILABLE},${M:-UNAVAILABLE}" >> "$CSV"
  sleep "$IV"
done
