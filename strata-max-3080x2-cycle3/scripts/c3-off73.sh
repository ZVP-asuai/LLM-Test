# c3-off73.sh — измерение официального engine 0.1.73 (конфиг c2-OFF73.json) цепочкой cycle2c, короткая батарея MINI,
# с одновременной выборкой потоков в контейнере (c3-sampler3) и на хосте (отдельный скрипт через ssh)
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208; cd $D
ls -la $D2/c2-OFF73.json; grep -o '"[^"]*strata-engine[^"]*"' $D2/c2-OFF73.json | sort -u | head -n 3
echo "diff vs c2-BASE:"; diff <(python3 -c "import json;d=json.load(open('$D2/c2-BASE.json'));print('\n'.join(d['args']))") <(python3 -c "import json;d=json.load(open('$D2/c2-OFF73.json'));print('\n'.join(d['args']))") | head -n 12
nohup python3 $D/c3-sampler3.py $D/c3-diag4-sampler.txt 270 > $D/c3-diag4-sampler.err 2>&1 &
echo "OFF73_START $(date +%T)"
DEADLINE_TIME=23:50:00 MINI=1 nohup setsid bash chain-cycle2c.sh C3 OFF73 > chain-C3.console 2>&1 < /dev/null &
sleep 4
for i in $(seq 1 56); do grep -q "=== CHAIN_DONE C3" chain-C3.console 2>/dev/null && break; sleep 5; done
echo "OFF73_WAIT_END $(date +%T)"; pkill -f "c3-sampler3.py"
cut -c1-330 chain-C3.console
