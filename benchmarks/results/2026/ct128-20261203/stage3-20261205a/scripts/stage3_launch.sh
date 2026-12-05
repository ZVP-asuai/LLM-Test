#!/bin/bash
# stage3_launch.sh <RUN> "<EXTRA>" <запись> ... — GPU LAB, этап 3: отцепленный запуск пакета stage3_run.sh (по одной
# записи за раз; движок этапа 3, конфигурации A / B / C). Все потоки от ssh отвязаны, сессия ct128.sh закрывается сразу.
# Журнал пакета: logs/<RUN>-batch.log (не перезаписывается). Формат записи — в заголовке stage3_run.sh.
L=/ct128-lab-20261203
S=/var/lib/strata-data/ct128-lab-20261204/stage2
SCRIPT=${SCRIPT:-stage3_run.sh}
RUN=$1; X=$2; shift 2
mkdir -p "$L/runs/$RUN" "$L/logs"
LOG=$L/logs/$RUN-batch.log
[ -e "$LOG" ] && { echo "log exists: $LOG (история не перезаписывается)"; exit 2; }
cd $L/harness || exit 2
echo "$(date +%H:%M:%S) LAUNCH run=$RUN script=$SCRIPT extra=[$X] entries=$*" > "$LOG"
RUN="$RUN" EXTRA="$X" setsid nohup bash "$S/$SCRIPT" "$@" >> "$LOG" 2>&1 < /dev/null &
echo "launched pid $! log $LOG"
