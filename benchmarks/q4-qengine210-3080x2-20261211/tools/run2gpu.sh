#!/bin/bash
# run2gpu.sh — обёртка запуска бенчмарков на стенде 2xRTX 3080 (CT128, 11.12.2026).
# Выставляет Q4_UUID (карта для PL/телеметрии) и Q4_EXTRA (профиль движка: tensor parallel
# на две карты), затем передаёт все аргументы как есть в q4_bench.py.
# Пример:  bash /root/q4lab/run2gpu.sh battery --pl 260 --sweep matrix1
# Все прогоны пишутся в /root/q4lab/results/runs.jsonl (та же методика, что 10.12).
set -u
if [ -z "${Q4_UUID:-}" ]; then
  export Q4_UUID="GPU-af8d5c12-56b0-619b-6a48-f7e2d33057c9"   # RTX 3080 @ 81:00.0 (в контейнере index 0)
fi
if [ -z "${Q4_EXTRA:-}" ]; then
  Q4_EXTRA='{"FLASH_PAR":"tp","QE_DEVICES":"0,1"}'
fi
export Q4_EXTRA
cd /root/q4lab || exit 2
exec python3 -u q4_bench.py "$@"