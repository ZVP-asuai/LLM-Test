#!/bin/bash
# handover3-cycle2.sh — после CHAIN_DONE R4 запустить принятие --aux-cpus auto (adopt-c2.sh). Журнал: handover.log.
D=/root/strata-research-20261208
{
echo "HANDOVER3_WAIT $(date +%T)"
until grep -q "=== CHAIN_DONE R4" $D/chain-R4.console 2>/dev/null; do
  sleep 3
  grep -q "THERMAL_STOP" $D/c2-temp-ext.log 2>/dev/null && { echo "THERMAL_ABORT $(date +%T)"; exit 0; }
  grep -q "THERMAL_STOP" $D/c2-temp-R2.log 2>/dev/null && { echo "THERMAL_ABORT $(date +%T)"; exit 0; }
  grep -q "DEADLINE_STOP" $D/chain-R4.console 2>/dev/null && { echo "DEADLINE_ABORT $(date +%T)"; exit 0; }
done
echo "R4_DONE_SEEN $(date +%T)"
cd $D
nohup setsid bash adopt-c2.sh > $D/adopt-c2.console 2>&1 < /dev/null &
sleep 2; echo "ADOPT_LAUNCHED $(date +%T)"
} >> $D/handover.log 2>&1 &
