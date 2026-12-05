#!/bin/bash
# pause_after_e3.sh — GPU LAB: закрытие фоновых пробников после конца опыта stall-20261205c (пауза программы владельцем,
# 05.12 04:44 MSK). Ждёт в журнале опыта строки STALL_AB_DONE, затем останавливает щуп mmap-замка (стоп-файл) и пробник
# остановок (SIGINT). Новых измерений не запускает. Журнал: logs/pause-after-e3.log. Запуск — только через setsid nohup.
L=/ct128-lab-20261203
LOG=$L/logs/stall-20261205c-batch.log
OUT=$L/logs/pause-after-e3.log
echo "$(date '+%H:%M:%S') watcher start pid $$" >> "$OUT"
n=0
until grep -q 'STALL_AB_DONE' "$LOG" 2>/dev/null; do
  n=$((n + 1))
  if [ "$n" -ge 240 ]; then echo "$(date '+%H:%M:%S') TIMEOUT: E3 not finished in 60 min - probe and sampler left running" >> "$OUT"; exit 2; fi
  sleep 15
done
touch "$L/mmap_probe.stop"
if [ -s "$L/stall_sample.pid" ]; then kill -INT "$(cat "$L/stall_sample.pid")" 2>/dev/null; fi
sleep 3
echo "$(date '+%H:%M:%S') E3: $(grep 'STALL_AB_DONE' "$LOG" | tail -n 1 | cut -c1-80); stop-file for probe set, SIGINT sent to sampler" >> "$OUT"
echo "остались процессы движка/пробников (пусто — чисто):" >> "$OUT"
ps -eo pid,args --no-headers | grep -E 'stall_sample|mmap_probe|stall_reader|s3-four/build/strata|run_golden' | grep -v grep | cut -c1-120 >> "$OUT"
echo "$(date '+%H:%M:%S') PAUSE_CLEAN done" >> "$OUT"
