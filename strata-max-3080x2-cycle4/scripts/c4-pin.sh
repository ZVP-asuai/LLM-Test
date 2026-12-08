D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
echo "T0 $(date +%T)"
pkill -f "c4-watch-c5.s[h]"; sleep 1
echo "old watcher alive: $(pgrep -f 'c4-watch-c5.s[h]' | wc -l)"
if pgrep -f "chain-cycle4b.s[h] C6" >/dev/null; then
  echo "OLD_C6_RUNNING at $(date +%T) -> stopping"
  kill "$(cat $D/.wd-C6 2>/dev/null)" 2>/dev/null; pkill -f "chain-cycle4b.s[h] C6"; pkill -f "parC2.py 1 C6-"; sleep 1; systemctl stop strata-c2
  for f in chain-C6.console c4-probes-C6.jsonl c4-run-C6.log c4-temp-C6.log server-c2-C6.log; do [ -f $D/$f ] && mv $D/$f $D/oldplan-$f; done
fi
python3 - <<'PY'
import json, copy
D2='/var/lib/strata-data/strata-research-20261208'
c=json.load(open(D2+'/c2-BASE.json'))
x=copy.deepcopy(c)
a=x['args']
i=a.index('--pool-workers'); a[i+1]='12'
a += ['--pool-cores','22,42,43,47,49,53,56,58,59,60,61,62','--host-core','last']
json.dump(x,open(D2+'/c2-PIN.json','w'),indent=1)
print('PIN: pool-workers ->', a[i+1], '| tail:', a[-4:], '| user_args has pool-workers:', '--pool-workers' in x.get('user_args', []), '| env DIAG:', x['env'].get('STRATA_DIAG_POOL'))
PY
touch $D2/c2-PIN.no128 $D2/c2-C77.no128; rm -f $D2/c2-BASE5.long255
chmod 644 $D2/c2-PIN.json; ls $D2 | tr '\n' ' '; echo
cat > $D/c4-watch-c5b.sh <<'W'
#!/bin/bash
# c4-watch-c5b.sh — дождаться конца цепочки C5 и запустить C6: PIN (размещение пула вне CPU контейнера CT131) -> BASE5 -> C77
D=/root/strata-research-20261208
for i in $(seq 1 120); do grep -aq "=== CHAIN_DONE C5" $D/chain-C5.console && break; sleep 3; done
echo "watch-c5b fired $(date +%T)" >> $D/c4-watch-c5b.log
DEADLINE_TIME=00:56:30 nohup setsid bash $D/chain-cycle4b.sh C6 PIN BASE5 C77 > $D/chain-C6.console 2>&1 < /dev/null &
W
sed -i 's/\r$//' $D/c4-watch-c5b.sh
nohup setsid bash $D/c4-watch-c5b.sh > /dev/null 2>&1 < /dev/null &
sleep 1
echo "new watcher: $(pgrep -fa 'c4-watch-c5b.s[h]' | cut -c1-80)"
echo "C5 console tail:"; grep -aE "^=== |^API_8080|RESTART|RECREAT" $D/chain-C5.console | tail -n 4
echo "T1 $(date +%T)"
