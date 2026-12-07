#!/usr/bin/env bash
# temp-watchdog4.sh — resume-sweep guard. Kill ONLY at >=68C (TZ hard stop). Warn at >=66C.
for i in $(seq 1 400); do
  TMAX=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  TMAXI=${TMAX%%.*}
  if [ -n "${TMAXI:-}" ] && [ "$TMAXI" -ge 68 ] 2>/dev/null; then
    echo "TEMP4: ${TMAX}C >= 68C — TZ hard stop, killing resume sweep"
    pkill -f "run-s3-resume.sh"; pkill -f "bench-qe.py"
    exit 2
  fi
  if [ -n "${TMAXI:-}" ] && [ "$TMAXI" -ge 66 ] 2>/dev/null; then
    if [ "${WARNED:-0}" = "0" ]; then echo "TEMP4 WARN: ${TMAX}C >= 66C (under TZ 68 — continuing)"; WARNED=1; fi
  elif [ -n "${TMAXI:-}" ] && [ "$TMAXI" -lt 66 ] 2>/dev/null; then
    WARNED=0
  fi
  if ! pgrep -f "run-s3-resume.sh" >/dev/null 2>&1; then
    echo "TEMP4: no resume sweep running, last temp ${TMAX}C"; exit 0
  fi
  sleep 10
done
echo "TEMP4: window expired, last temp ${TMAX}C"; exit 0
