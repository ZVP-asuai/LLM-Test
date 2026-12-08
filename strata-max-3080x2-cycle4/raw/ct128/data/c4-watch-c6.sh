#!/bin/bash
# c4-watch-c6.sh — дождаться конца цепочки C6 и запустить C7: PIN2 (повтор размещения PIN; только короткие пробы до дедлайна)
D=/root/strata-research-20261208
for i in $(seq 1 200); do grep -aq "=== CHAIN_DONE C6" $D/chain-C6.console && break; sleep 3; done
echo "watch-c6 fired $(date +%T)" >> $D/c4-watch-c6.log
DEADLINE_TIME=00:57:20 nohup setsid bash $D/chain-cycle4b.sh C7 PIN2 > $D/chain-C7.console 2>&1 < /dev/null &
