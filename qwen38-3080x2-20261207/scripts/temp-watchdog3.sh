#!/usr/bin/env bash
# temp-watchdog3.sh — 400x10s (~67 min) guard for the s3 sweep: kill sweep+bench if any GPU > 66C.
# FIX 2026-12-07: integer-part compare (nvidia-smi temps are floats; bash [ ] chokes on them).
for i in $(seq 1 400); do
  TMAX=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  TMAXI=${TMAX%%.*}
  if [ -n "${TMAXI:-}" ] && [ "$TMAXI" -gt 66 ] 2>/dev/null; then
    echo "TEMP3: ${TMAX}C > 66C — killing sweep"
    pkill -f "run-s3-sweep.sh"; pkill -f "bench-qe.py"
    exit 2
  fi
  if ! pgrep -f "run-s3-sweep.sh" >/dev/null 2>&1; then
    echo "TEMP3: no sweep running, last temp ${TMAX}C"; exit 0
  fi
  sleep 10
done
echo "TEMP3: window expired, last temp ${TMAX}C"; exit 0
