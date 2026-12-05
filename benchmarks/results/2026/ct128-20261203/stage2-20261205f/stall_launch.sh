#!/bin/bash
# stall_launch.sh — GPU LAB: отцепленный запуск пробника остановок движка (stall_sample.py) на ядре 48 с низким приоритетом.
# Журнал — logs/stall-sample-<дата>.log (не перезаписывается). Останов — kill <pid> (pid пишется в .pid).
L=/ct128-lab-20261203
LOG=$L/logs/stall-sample-20261205.log
[ -e "$LOG" ] && { echo "exists: $LOG"; exit 2; }
[ -s "$L/stall_sample.py" ] || { echo "no $L/stall_sample.py"; exit 2; }
cd $L || exit 2
echo "$(date +%H:%M:%S) launch hours=$1" > "$LOG"
taskset -c 48 nice -n 19 setsid nohup python3 $L/stall_sample.py "$1" "$LOG" >> "$LOG.launch" 2>&1 < /dev/null &
echo $! > "$L/stall_sample.pid"
echo "launched pid $! log $LOG"
