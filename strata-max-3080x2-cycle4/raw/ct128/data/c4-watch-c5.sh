#!/bin/bash
# c4-watch-c5.sh — ждёт окончания цепочки C5 и сразу запускает цепочку C6 (без простоя GPU).
D=/root/strata-research-20261208
for i in $(seq 1 1500); do grep -q "=== CHAIN_DONE C5" $D/chain-C5.console 2>/dev/null && break; sleep 2; done
echo "WATCHER: C5 done, starting C6 $(date +%T)"
DEADLINE_TIME=${DL:-00:57:30} nohup setsid bash $D/chain-cycle4b.sh C6 BASE5 C77 DCONF > $D/chain-C6.console 2>&1 < /dev/null &
