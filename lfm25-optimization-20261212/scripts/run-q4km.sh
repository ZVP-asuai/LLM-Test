#!/usr/bin/env bash
# run-q4km.sh — ТЗ№2 Этап 3: Q4_K_M (13.53 GiB). Расчёт VRAM ДО запуска (зафиксирован в отчёте):
#   QAD-Q4_0: веса 12.65 GiB + оверхед (KV f16@131072 + буферы + CUDA ctx) 3661 MiB = 16615 MiB.
#   Q4_K_M:  веса 13854 MiB → ожидаемый итог ~17515 MiB, запас ~2965 MiB >= 1024 MiB ✓
# Прогон: A (spot) + C 128K, прогрев+2 замера, KV f16, b2048/ub2048, temp 0. Мониторинг v2.
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs
CFG=q4km
GGUF=/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-Q4_K_M.gguf
[ -f "$GGUF" ] || { echo "нет $GGUF — сначала перенос на склад"; exit 2; }

tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
for i in $(seq 1 18); do [ "$(tempC)" -le 68 ] && break; sleep 10; done

LC_MODEL=$GGUF LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=none \
  bash $LAB/lab/start-llamacpp.sh f16 > $LOG/start-$CFG.log 2>&1 || { echo START_FAIL; exit 3; }
SPID=$(cat $LAB/logs/llamacpp.pid)
nohup bash $LAB/lab/mon.sh "$SPID" 2 "$LOG/mon-lc-$CFG.csv" >/dev/null 2>&1 < /dev/null &
MPID=$!
echo "=== CFG $CFG: VRAM после загрузки ==="
nvidia-smi --query-gpu=memory.used,memory.total,temperature.gpu --format=csv,noheader

BENCH_CFG=$CFG BENCH_TESTS="A C" bash $LAB/lab/bench.sh llamacpp http://127.0.0.1:8081/v1 2
kill $MPID 2>/dev/null; pkill -f 'bin/llama-server' 2>/dev/null
echo Q4KM_DONE
