#!/usr/bin/env bash
# tz3-chain2.sh — ТЗ №3: ждёт окончания Этапа A (SPEEDA_DONE), затем серийно B -> C.
set -u
TZ3=/opt/ct128-lab/tz3
i=0
until grep -qa SPEEDA_DONE $TZ3/speedA.log 2>/dev/null || [ $i -ge 60 ]; do sleep 15; i=$((i+1)); done
grep -qa SPEEDA_DONE $TZ3/speedA.log 2>/dev/null || echo "=== A_NOT_DONE_TIMEOUT"
sleep 5
bash $TZ3/quality3.sh > $TZ3/qualityB.log 2>&1
echo "=== B_RC=$? $(date +%H:%M:%S)"
sleep 5
bash $TZ3/cache3.sh > $TZ3/cacheC.log 2>&1
echo "=== C_RC=$? $(date +%H:%M:%S)"
echo TZ3_CHAIN_DONE
