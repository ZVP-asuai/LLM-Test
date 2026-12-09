#!/bin/bash
# test-dummy2.sh — CT128: вся цепочка на имитаторе (без GPU и без прода): два "конфига" SIMA (300 ток/с) и SIMB (330 ток/с),
# телеметрия lab по процессу имитатора, файлы inst-*, разбор c6-analyze. Данные имитатора — только для проверки инструментов.
D6=/root/strata-research-20261208/c6/data
taskset -c 36 python3 $D6/../c6-sample.py --role lab --secs 0 --pid-parent 0 --out $D6/lab-EMPTY.jsonl >/dev/null 2>&1 & SP=$!
for spec in "SIMA 300 DUMMY1" "SIMB 330 DUMMY2"; do set -- $spec
  python3 $D6/../c6-dummy.py --port 8099 --elog /tmp/c6-dummy-engine.log --tok-s $2 & DP=$!
  sleep 1; : > /tmp/c6-dummy-engine.log
  taskset -c 36 python3 $D6/../c6-sample.py --role lab --secs 0 --pid-parent $DP --out $D6/lab-$3.jsonl & LP=$!
  python3 $D6/../c6-probe.py --port 8099 --elog /tmp/c6-dummy-engine.log --out $D6/req-$3.jsonl --run $3 --cfg $1 --seq short --pid $DP --t-launch $(date +%s.%N)
  kill $DP $LP 2>/dev/null; sleep 1
  printf '{"run": "%s", "cfg": "%s", "pair": 1, "startup_bad": [], "thermal_max": 20}' $3 $1 > $D6/inst-$3.json
done
kill $SP 2>/dev/null; rm -f $D6/lab-EMPTY.jsonl
echo "DUMMY2_DONE $(date +%T)"
python3 $D6/../c6-analyze.py $D6 --a SIMA --b SIMB --out $D6/analyze-DUMMY.txt
