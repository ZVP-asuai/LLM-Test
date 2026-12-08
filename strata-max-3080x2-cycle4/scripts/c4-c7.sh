D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
date +%T
cp -f $D2/c2-PIN.json $D2/c2-PIN2.json; touch $D2/c2-PIN2.no128; chmod 644 $D2/c2-PIN2.json
cat > $D/c4-watch-c6.sh <<'W'
#!/bin/bash
# c4-watch-c6.sh — дождаться конца цепочки C6 и запустить C7: PIN2 (повтор размещения PIN; только короткие пробы до дедлайна)
D=/root/strata-research-20261208
for i in $(seq 1 200); do grep -aq "=== CHAIN_DONE C6" $D/chain-C6.console && break; sleep 3; done
echo "watch-c6 fired $(date +%T)" >> $D/c4-watch-c6.log
DEADLINE_TIME=00:57:20 nohup setsid bash $D/chain-cycle4b.sh C7 PIN2 > $D/chain-C7.console 2>&1 < /dev/null &
W
sed -i 's/\r$//' $D/c4-watch-c6.sh
nohup setsid bash $D/c4-watch-c6.sh > /dev/null 2>&1 < /dev/null &
sleep 1; echo "watcher c6: $(pgrep -fa 'c4-watch-c6.s[h]' | cut -c1-70)"
echo "== C6 console"; grep -aE "^=== |^--- |^API_|PCIe share: the CPU pool takes" $D/chain-C6.console | cut -c1-200 | tail -n 12
