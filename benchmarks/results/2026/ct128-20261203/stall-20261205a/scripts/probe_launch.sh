#!/bin/bash
# probe_launch.sh <часы|0=до стоп-файла> — GPU LAB: отцепленный запуск щупа mmap-замка движка (mmap_probe.py, ядро 48, nice 19).
# Журнал — logs/mmap-probe-20261205.log (дописывается). Останов — появление файла /ct128-lab-20261203/mmap_probe.stop.
L=/ct128-lab-20261203
LOG=$L/logs/mmap-probe-20261205.log
[ -s "$L/mmap_probe.py" ] || { echo "no $L/mmap_probe.py"; exit 2; }
[ -s "$L/mmap_probe.pid" ] && kill -0 "$(cat "$L/mmap_probe.pid")" 2>/dev/null && { echo "already running pid $(cat "$L/mmap_probe.pid")"; exit 2; }
rm -f "$L/mmap_probe.stop"
echo "$(date +%H:%M:%S) launch hours=$1" >> "$LOG"
if [ "${1:-0}" != "0" ]; then
  WATCH="timeout --signal=INT $(( $1 * 3600 )) "
else
  WATCH=""
fi
cd $L || exit 2
# shellcheck disable=SC2086 - WATCH раскрывается в отдельные слова (timeout … или пусто)
taskset -c 48 nice -n 19 setsid nohup ${WATCH}python3 $L/mmap_probe.py "$LOG" "$L/mmap_probe.stop" >> "$LOG.launch" 2>&1 < /dev/null &
echo $! > "$L/mmap_probe.pid"
echo "launched probe pid $! log $LOG"
