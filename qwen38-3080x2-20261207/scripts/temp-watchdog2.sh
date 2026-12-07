#!/usr/bin/env bash
# temp-watchdog2.sh — FIX 2026-12-07: integer-part compare (float temps broke bash [ ]).
for i in $(seq 1 90); do
  TMAX=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  TMAXI=${TMAX%%.*}
  if [ -n "${TMAXI:-}" ] && [ "$TMAXI" -gt 66 ] 2>/dev/null; then
    echo "TEMP2: ${TMAX}C > 66C — killing ladder to respect 68C limit"
    pkill -f "run-ladder.sh"; pkill -f "run-s1.sh"; pkill -f "bench-qe.py"; pkill -f "run-s3-sweep.sh"
    exit 2
  fi
  if ! pgrep -f "run-ladder.sh|run-s1.sh|bench-qe.py|run-s3-sweep.sh" >/dev/null 2>&1; then
    echo "TEMP2: no ladder running, last temp ${TMAX}C"; exit 0
  fi
  sleep 10
done
echo "TEMP2: window expired, last temp ${TMAX}C"; exit 0
