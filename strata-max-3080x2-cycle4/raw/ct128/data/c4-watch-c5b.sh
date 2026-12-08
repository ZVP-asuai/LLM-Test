#!/bin/bash
# c4-watch-c5b.sh — дождаться конца цепочки C5 и запустить C6: PIN (размещение пула вне CPU контейнера CT131) -> BASE5 -> C77
D=/root/strata-research-20261208
for i in $(seq 1 120); do grep -aq "=== CHAIN_DONE C5" $D/chain-C5.console && break; sleep 3; done
echo "watch-c5b fired $(date +%T)" >> $D/c4-watch-c5b.log
DEADLINE_TIME=00:56:30 nohup setsid bash $D/chain-cycle4b.sh C6 PIN BASE5 C77 > $D/chain-C6.console 2>&1 < /dev/null &
