#!/bin/bash
# handover2-cycle2.sh — после CHAIN_DONE R3 запустить раунд подтверждения R4 (детерминированная батарея): BASE, AUX, OFF73.
D=/root/strata-research-20261208
{
echo "HANDOVER2_WAIT $(date +%T)"
until grep -q "=== CHAIN_DONE R3" $D/chain-R3.console 2>/dev/null; do
  sleep 3
  grep -q "THERMAL_STOP" $D/c2-temp-R2.log 2>/dev/null && { echo "THERMAL_ABORT $(date +%T)"; exit 0; }
done
echo "R3_DONE_SEEN $(date +%T)"
# внешний тепловой предохранитель для R4 (встроенный в цепочку тоже исправлен)
nohup setsid bash $D/wd-ext-cycle2b.sh R4 > /dev/null 2>&1 < /dev/null &
cd $D
DET=1 DEADLINE_TIME=22:36:00 nohup setsid bash chain-cycle2c.sh R4 BASE AUX OFF73 > $D/chain-R4.console 2>&1 < /dev/null &
sleep 2; echo "R4_LAUNCHED $(date +%T)"
} >> $D/handover.log 2>&1 &
