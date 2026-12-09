#!/bin/bash
# c6-run-pin-std.sh — CT128 (root): 5 пар BASE против PIN (короткая серия), затем полная серия на обоих (2 прохода).
# Отдельная серия BASE против BASEB остановлена после 2 экземпляров: загрузка модели занимает около 99 с на экземпляр,
# и три серии подряд не укладывались в согласованные ~30 минут. Прод возвращается тем же конфигом после каждого контроллера.
DD=/var/lib/strata-data/strata-research-20261208/c6runs
C6=/root/strata-research-20261208/c6
LOG=$DD/run-all.log
echo "RUN_ALL_START $(date +%T)"
python3 $C6/c6-paired.py --a BASE --b PIN --pairs 5 --seq short --tag pin5 --allow-stop-prod
python3 $C6/c6-analyze.py $DD --prefix pin5 --a BASE --b PIN --out $DD/analyze-pin5.txt > /dev/null
grep -q 'ABORT' $LOG && { echo "RUN_ALL_ABORT $(date +%T)"; exit 1; }
python3 $C6/c6-paired.py --a BASE --b PIN --pairs 1 --seq std --passes 2 --tag std --allow-stop-prod
python3 $C6/c6-analyze.py $DD --prefix std --a BASE --b PIN --out $DD/analyze-std.txt > /dev/null
echo "RUN_ALL_DONE $(date +%T)"
