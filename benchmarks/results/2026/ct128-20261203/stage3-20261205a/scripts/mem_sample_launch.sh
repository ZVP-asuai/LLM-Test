#!/bin/bash
# mem_sample_launch.sh — отцепленный запуск пробника памяти (mem_sample.sh) на ядре 48, nice 19.
# Отдельный файл-сценарий: отцепленные процессы на CT128 запускаются только через сценарий.
# Шаблон pgrep в квадратных скобках — чтобы процедура не находила саму себя в командной строке обёртки.
S=/var/lib/strata-data/ct128-lab-20261204/stage2
cd "$S" || exit 1
P=$(pgrep -f '[m]em_sample\.sh' | tr '\n' ' ')
if [ -n "$P" ]; then echo "sampler already running: $P"; exit 0; fi
setsid nohup taskset -c 48 nice -n 19 bash "$S/mem_sample.sh" "${1:-10800}" >/dev/null 2>&1 < /dev/null &
sleep 2
echo "sampler pid $(pgrep -f '[m]em_sample\.sh' | tr '\n' ' ')"
