#!/bin/bash
# stage3_status.sh <RUN> - GPU LAB, этап 3: состояние пакета stage3_run.sh, только чтение (во время измерений
# запускать под taskset -c 48 nice -n 19). Первая строка ответа:
#   DONE <строка STAGE3_BATCH_DONE | STAGE3_GUARD из журнала пакета>  - пакет закончился;
#   DEAD   - журнал есть, итогового маркера нет, процесса пакета нет (оборван или умер);
#   NOLOG  - журнал пакета ещё не создан (пакет не начинался);
#   ALIVE <число процессов пакета> - идёт.
# Далее - до 12 последних маркеров журнала (LAUNCH / START / END / STAGE3_), для DEAD - 6 последних строк.
L=/ct128-lab-20261203
LOG=$L/logs/$1-batch.log
[ -e "$LOG" ] || { echo NOLOG; exit 0; }
LINE=$(grep -E '^[0-9:]+ (STAGE3_BATCH_DONE|STAGE3_GUARD)' "$LOG" | tail -n 1)
if [ -n "$LINE" ]; then
  echo "DONE $LINE"
  grep -E '^[0-9:]+ (LAUNCH|START|END|STAGE3_)' "$LOG" | tail -n 12
  exit 0
fi
ALIVE=$(pgrep -fc 'bash .*[s]tage3_run.sh')
if [ "$ALIVE" = "0" ]; then
  echo DEAD
  tail -n 6 "$LOG"
else
  echo "ALIVE $ALIVE"
  grep -E '^[0-9:]+ (LAUNCH|START|END|STAGE3_)' "$LOG" | tail -n 4
fi
