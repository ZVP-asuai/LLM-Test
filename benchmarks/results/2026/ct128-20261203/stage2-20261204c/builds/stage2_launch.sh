#!/bin/bash
# stage2_launch.sh <RUN> "<EXTRA>" <запись> ... — GPU LAB, этап 2: отцепленный запуск пакета stage2_run2.sh
# (все потоки от ssh отвязаны, сессия ct128.sh закрывается сразу). Журнал пакета: logs/<RUN>-batch.log.
L=/ct128-lab-20261203
S=/var/lib/strata-data/ct128-lab-20261204/stage2
RUN=$1; X=$2; shift 2
mkdir -p "$L/runs/$RUN" "$L/logs"
LOG=$L/logs/$RUN-batch.log
[ -e "$LOG" ] && { echo "log exists: $LOG (история не перезаписывается)"; exit 2; }
cd "$L/harness" || exit 2
echo "$(date +%H:%M:%S) LAUNCH run=$RUN extra=[$X] entries=$*" > "$LOG"
RUN="$RUN" EXTRA="$X" setsid nohup bash "$S/stage2_run2.sh" "$@" >> "$LOG" 2>&1 < /dev/null &
echo "launched pid $! log $LOG"
