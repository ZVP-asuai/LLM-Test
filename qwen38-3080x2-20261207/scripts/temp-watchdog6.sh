#!/usr/bin/env bash
# temp-watchdog6.sh — tail-run guard: kill ONLY at >=68C (TZ hard stop), warn >=66C.
for i in $(seq 1 150); do
  TMAX=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  TMAXI=${TMAX%%.*}
  if [ -n "${TMAXI:-}" ] && [ "$TMAXI" -ge 68 ] 2>/dev/null; then
    echo "TEMP6: ${TMAX}C >= 68C — TZ hard stop, killing tail run"
    pkill -f "run-s3-tail.sh"; pkill -f "bench-qe.py"
    exit 2
  fi
  if [ -n "${TMAXI:-}" ] && [ "$TMAXI" -ge 66 ] 2>/dev/null; then
    if [ "${WARNED:-0}" = "0" ]; then echo "TEMP6 WARN: ${TMAX}C >= 66C (under TZ 68 — continuing)"; WARNED=1; fi
  elif [ -n "${TMAXI:-}" ] && [ "$TMAXI" -lt 66 ] 2>/dev/null; then
    WARNED=0
  fi
  if ! pgrep -f "run-s3-tail.sh" >/dev/null 2>&1; then
    echo "TEMP6: no tail run, last temp ${TMAX}C"; exit 0
  fi
  sleep 10
done
echo "TEMP6: window expired, last temp ${TMAX}C"; exit 0
