#!/bin/bash
# c6-run-all.sh — CT128 (root): вся согласованная серия подряд, один простой прода на время серии, затем разбор.
# 1) BASE против BASEB (байт-в-байт та же конфигурация): воспроизводимость базы, 5 пар, короткая серия;
# 2) BASE против PIN, 5 пар, короткая серия; 3) полная серия (порядок запросов, изображение, повтор префикса,
# длинная генерация), 2 прохода. Прод возвращается тем же конфигом в конце каждого запуска контроллера.
# Если контроллер прекратил серию (ABORT — экземпляр не отработал), остальные запуски не начинаются.
DD=/var/lib/strata-data/strata-research-20261208/c6runs
C6=/root/strata-research-20261208/c6
LOG=$DD/run-all.log
echo "RUN_ALL_START $(date +%T)"
python3 $C6/c6-paired.py --a BASE --b BASEB --pairs 5 --seq short --tag base5 --allow-stop-prod
python3 $C6/c6-analyze.py $DD --prefix base5 --a BASE --b BASEB --out $DD/analyze-base5.txt > /dev/null
grep -q 'ABORT' $LOG && { echo "RUN_ALL_ABORT $(date +%T)"; exit 1; }
python3 $C6/c6-paired.py --a BASE --b PIN --pairs 5 --seq short --tag pin5 --allow-stop-prod
python3 $C6/c6-analyze.py $DD --prefix pin5 --a BASE --b PIN --out $DD/analyze-pin5.txt > /dev/null
grep -q 'ABORT' $LOG && { echo "RUN_ALL_ABORT $(date +%T)"; exit 1; }
python3 $C6/c6-paired.py --a BASE --b PIN --pairs 1 --seq std --passes 2 --tag std --allow-stop-prod
python3 $C6/c6-analyze.py $DD --prefix std --a BASE --b PIN --out $DD/analyze-std.txt > /dev/null
echo "RUN_ALL_DONE $(date +%T)"
