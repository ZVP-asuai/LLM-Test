#!/bin/bash
# mem_sample.sh [секунды] — проба состояния памяти CT128 каждые 10 с (страницный кэш контейнера по /proc/meminfo
# и memory.stat cgroup) в logs/mem-sample-20261205.log. Цель: объяснить разброс скорости загрузки весов при
# холодном старте (1,5–4,7 ГиБ/с у одной и той же модели) — кэш файла или ввод-вывод узла.
# Работает на вспомогательном ядре 48 с nice 19 (правило лаборатории для посторонних команд во время измерений).
L=/ct128-lab-20261203/logs/mem-sample-20261205.log
END=$(( $(date +%s) + ${1:-10800} ))
echo "$(date +%H:%M:%S) sampler start pid $$ interval 10 s until $(date -d @$END +%H:%M:%S)" >> "$L"
while [ "$(date +%s)" -lt "$END" ]; do
  M=$(grep -E '^(MemFree|MemAvailable|Cached):' /proc/meminfo | tr -s ' ' | tr '\n' ' ')
  S=$(grep -E '^(anon|file|inactive_file|active_file) ' /sys/fs/cgroup/memory.stat | cut -d' ' -f2 | tr '\n' ' ')
  echo "$(date +%H:%M:%S) $M| stat(anon file inactive_file active_file): $S| gpu0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1 2>/dev/null)" >> "$L"
  sleep 10
done
echo "$(date +%H:%M:%S) sampler end" >> "$L"
