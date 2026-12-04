#!/bin/bash
# stage2_after_run.sh <run> <id-записи> <дерево> ... — GPU LAB, этап 2: ждёт окончания прогона (STAGE2_BATCH_DONE в журнале
# пакета прогона) и запускает очередь сборок stage2_build_queue.sh. id-записи — только для подсчёта строк в журнале
# <run>-<id>.log. Сборка при занятом GPU не начинается: скрипт сборки сам отказывается, если идёт измерение или занята память карт.
L=/ct128-lab-20261203
S=/var/lib/strata-data/ct128-lab-20261204/stage2
say() { echo "$(date +%H:%M:%S) $*"; }
say "waiting for run $1"
until grep -q -E 'STAGE2_BATCH_DONE|STAGE2_ENTRY_FAILED' "$L/logs/$1-batch.log" 2>/dev/null; do sleep 5; done
sleep 15
if grep -q 'STAGE2_ENTRY_FAILED' "$L/logs/$1-batch.log"; then say "run $1 failed - builds not started"; exit 3; fi
say "run $1 finished: $(grep -c '^RESULT .*valid=True' "$L/logs/$1-$2.log") valid rows in $2"
exec bash "$S/stage2_build_queue.sh" "${@:3}"
