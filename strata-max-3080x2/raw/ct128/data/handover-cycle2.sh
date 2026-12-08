#!/bin/bash
# handover-cycle2.sh — после метки R2-BASE_DONE снять цепочку R2 (в ней нет остановки между вариантами)
# и запустить исправленную chain-cycle2b.sh для остальных вариантов. Журнал: handover.log.
D=/root/strata-research-20261208
{
echo "HANDOVER_WAIT $(date +%T)"
until grep -q "=== R2-BASE_DONE" $D/chain-R2.console; do
  sleep 2
  grep -q "=== CHAIN_DONE R2" $D/chain-R2.console && { echo "R2_ALREADY_DONE $(date +%T)"; exit 0; }
done
echo "BASE_DONE_SEEN $(date +%T)"
pkill -f "chain-cycle2.s[h] R2"; sleep 1
kill "$(cat $D/.wd-R2 2>/dev/null)" 2>/dev/null
systemctl stop strata-c2; sleep 6
echo "STOPPED $(date +%T)"; nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
cd $D
DEADLINE_TIME=22:38:00 nohup setsid bash chain-cycle2b.sh R3 AUX MTP PREF > $D/chain-R3.console 2>&1 < /dev/null &
sleep 2; echo "R3_LAUNCHED $(date +%T)"
} > $D/handover.log 2>&1 &
