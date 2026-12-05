#!/bin/bash
# stall_relaunch.sh <часы> — GPU LAB: перезапуск пробника остановок движка (новая версия stall_sample.py) с продолжением
# того же журнала. Старый процесс завершается сигналом INT (буфер журнала сбрасывается на диск), ожидание до 3 с.
L=/ct128-lab-20261203
LOG=$L/logs/stall-sample-20261205.log
[ -s "$L/stall_sample.py" ] || { echo "no $L/stall_sample.py"; exit 2; }
[ -e "$LOG" ] || { echo "no $LOG"; exit 2; }
if [ -s "$L/stall_sample.pid" ]; then
  P=$(cat "$L/stall_sample.pid")
  if [ -n "$P" ] && kill -0 "$P" 2>/dev/null; then
    kill -INT "$P"
    for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do kill -0 "$P" 2>/dev/null || break; sleep 0.2; done
    kill -0 "$P" 2>/dev/null && kill -TERM "$P"
    for i in 1 2 3 4 5; do kill -0 "$P" 2>/dev/null || break; sleep 0.2; done
    echo "stopped old pid $P"
  fi
fi
cd $L || exit 2
echo "$(date +%H:%M:%S) relaunch v2 hours=$1" >> "$LOG"
taskset -c 48 nice -n 19 setsid nohup python3 $L/stall_sample.py "$1" "$LOG" >> "$LOG.launch" 2>&1 < /dev/null &
echo $! > "$L/stall_sample.pid"
echo "relaunched pid $! log $LOG"
