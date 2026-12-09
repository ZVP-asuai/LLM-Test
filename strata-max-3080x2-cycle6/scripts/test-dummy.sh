#!/bin/bash
# test-dummy.sh — CT128: регистратор против имитатора API (порт 8099, без GPU и без прода), затем разбор на реальном журнале прода (чтение).
D6=/root/strata-research-20261208/c6
python3 $D6/c6-dummy.py --port 8099 --elog /tmp/c6-dummy-engine.log --tok-s 300 & DP=$!
sleep 1; : > /tmp/c6-dummy-engine.log
python3 $D6/c6-probe.py --port 8099 --elog /tmp/c6-dummy-engine.log --out $D6/data/dummy-req.jsonl --run DUMMY1 --cfg DUMMY --seq std --passes 2 --pid $DP --t-launch $(date +%s.%N)
kill $DP 2>/dev/null
echo "DUMMY_TEST_DONE $(date +%T)"
python3 $D6/selftest.py /var/lib/strata-data/strata-restored-20261208/server.log
