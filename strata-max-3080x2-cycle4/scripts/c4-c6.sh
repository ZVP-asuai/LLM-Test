D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
sed -i 's/\r$//' $D/chain-cycle4b.sh; bash -n $D/chain-cycle4b.sh && echo SYNTAX_OK || exit 1
python3 - <<'PY'
import json
D2='/var/lib/strata-data/strata-research-20261208'
x=json.load(open(D2+'/c2-BASE.json'))
for k in ('args','user_args'):
    if '--draft-conf' in x[k]: x[k][x[k].index('--draft-conf')+1]='0.7'
json.dump(x,open(D2+'/c2-DCONF.json','w'),indent=1)
print('user_args:', ' '.join(map(str,x['user_args'])))
PY
chmod 644 $D2/c2-DCONF.json; touch $D2/c2-BASE5.no128 $D2/c2-BASE5.long255
cat > $D/c4-watch-c5.sh <<'EOS'
#!/bin/bash
# c4-watch-c5.sh — ждёт окончания цепочки C5 и сразу запускает цепочку C6 (без простоя GPU).
D=/root/strata-research-20261208
for i in $(seq 1 1500); do grep -q "=== CHAIN_DONE C5" $D/chain-C5.console 2>/dev/null && break; sleep 2; done
echo "WATCHER: C5 done, starting C6 $(date +%T)"
DEADLINE_TIME=${DL:-00:57:30} nohup setsid bash $D/chain-cycle4b.sh C6 BASE5 C77 DCONF > $D/chain-C6.console 2>&1 < /dev/null &
EOS
sed -i 's/\r$//' $D/c4-watch-c5.sh
nohup setsid bash $D/c4-watch-c5.sh > $D/c4-watch-c5.log 2>&1 < /dev/null &
sleep 1; date +%T; echo WATCHER_STARTED
grep -E "^--- |^=== C5|API_" $D/chain-C5.console | cut -c1-200
