#!/bin/bash
# c6-final-analyze.sh — итоговый разбор серии на CT128. Запускать только после окончания измерений
# (разбор идёт на ядре 36 — вне пула PIN, но соседнем по гиперпоточности с ядром 4 из пула BASE).
D6=/root/strata-research-20261208/c6
DD=/var/lib/strata-data/strata-research-20261208/c6runs
H="$D6/data/host-1520.jsonl $D6/data/host-1533.jsonl"
date +%T
rm -f $DD/*.err
python3 -m py_compile $D6/c6-correlate.py $D6/c6-repro.py $D6/c6-analyze.py $D6/c6-captures.py $D6/c6-steps.py $D6/c6-stallview.py $D6/c6-coldstart.py || exit 1
taskset -c 36 python3 $D6/c6-repro.py $DD --cfg BASE --cfg PIN > $DD/repro.txt 2> $DD/repro.err; echo "repro rc=$?"
for p in pin5 std base5; do
  taskset -c 36 python3 $D6/c6-analyze.py $DD --prefix $p --a BASE --b PIN --out $DD/analyze-$p.txt > /dev/null 2>> $DD/analyze.err; echo "analyze $p rc=$?"
  taskset -c 36 python3 $D6/c6-correlate.py $DD --host $H --prefix $p --out $DD/correlate-$p.txt > /dev/null 2>> $DD/correlate.err; echo "correlate $p rc=$?"
  taskset -c 36 python3 $D6/c6-correlate.py $DD --host $H --prefix $p --table --out $DD/correlate-$p-table.txt > /dev/null 2>> $DD/correlate.err; echo "correlate $p table rc=$?"
done
taskset -c 36 python3 $D6/c6-correlate.py $DD --host $H --out $DD/correlate-all.txt > /dev/null 2>> $DD/correlate.err; echo "correlate all rc=$?"
for p in std pin5 base5; do taskset -c 36 python3 $D6/c6-sequence.py $DD --prefix $p --out $DD/sequence-$p.txt > /dev/null 2>> $DD/sequence.err; echo "sequence $p rc=$?"; done
for p in std pin5 base5; do taskset -c 36 python3 $D6/c6-steps.py $DD --prefix $p --out $DD/steps-$p.txt > /dev/null 2>> $DD/steps.err; echo "steps $p rc=$?"; done
taskset -c 36 python3 $D6/c6-steps.py $DD --out $DD/steps-all.txt > /dev/null 2>> $DD/steps.err; echo "steps all rc=$?"
taskset -c 36 python3 $D6/c6-captures.py $DD --host $H --out $DD/captures.txt > /dev/null 2>> $DD/captures.err; echo "captures rc=$?"
taskset -c 36 python3 $D6/c6-coldstart.py --data $DD --out $DD/coldstart.txt > /dev/null 2>> $DD/coldstart.err; echo "coldstart rc=$?"
# самая длинная пауза каждого экземпляра: по строкам телеметрии хоста и CT128 вокруг неё
n=0
for f in $DD/engine-*.log; do
  r=$(basename $f .log); r=${r#engine-}
  [ -f $DD/req-$r.jsonl ] || continue   # экземпляр, остановленный до первого запроса
  taskset -c 36 python3 $D6/c6-stallview.py $DD --host $H --run $r --out $DD/stallview-$r.txt > /dev/null 2>> $DD/stallview.err && n=$((n+1))
done; echo "stallview ok=$n rc=$?"
# строка «Last time, Strata did not end normally (… ran out of memory)» — заставка движка при каждом старте после
# жёсткой остановки лабораторного экземпляра, не ошибка; считаем и без неё
grep -iE "CUDA error|out of memory|Traceback" $DD/engine-*.log $DD/server-*.log $DD/pilot-1520/*.log | grep -vc "Last time, Strata did not end normally"
grep -iE "CUDA error|out of memory|Traceback" $DD/engine-*.log $DD/server-*.log $DD/pilot-1520/*.log | grep -v "Last time, Strata did not end normally" | cut -c1-200
echo ERRSCAN_DONE
for e in $DD/*.err; do [ -s "$e" ] && { echo "==> $e"; head -c 1200 "$e"; }; done
date +%T
echo FINAL_ANALYZE_DONE
