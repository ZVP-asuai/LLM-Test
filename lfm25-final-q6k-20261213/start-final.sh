#!/usr/bin/env bash
# start-final.sh — ТЗ №4: воспроизводимый запуск ФИНАЛЬНОЙ конфигурации.
# Вердикт §12 (report-RU.md §1): QAD Q4_0 полностью на GPU — переход на Q6_K отклонён
# (качество: 1 победа из 8 типов заданий, плата ×2–3 wall/decode, резерв VRAM ниже цели).
# Значения согласованы с final-config.env; см. также rollback.md.
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs

MODEL="${FINAL_MODEL:-/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf}"
NCMOE="${FINAL_NCMOE:-0}"          # 0 = все слои на GPU (финал); 8 = запасной Q6_K-вариант B8
MOE_MIB="${FINAL_MOE_MIB:-0}"      # Expert Cache: не подтверждён — оставаться на 0
MOE_SHARE="${FINAL_MOE_SHARE:-0}"
THREADS="${FINAL_THREADS:-}"       # пусто = все онлайн CPU
PORT="${FINAL_PORT:-8081}"

pkill -f 'llama-serve[r]' 2>/dev/null || true; sleep 2
ARGS=( -m "$MODEL" -ngl 99 -c 131072 -fa on -b 2048 -ub 2048
       -ctk f16 -ctv f16 --parallel 1 --load-mode mlock --fit off
       --host 127.0.0.1 --port "$PORT" )
[ "$NCMOE" != "0" ] && ARGS+=( --n-cpu-moe "$NCMOE" )
[ "$MOE_MIB" != "0" ] && ARGS+=( --moe-cache-mib "$MOE_MIB" )
[ "$MOE_SHARE" != "0" ] && ARGS+=( --moe-cache-cpu-share "$MOE_SHARE" )
[ -n "$THREADS" ] && ARGS+=( -t "$THREADS" )
nohup "$LAB/llamacpp/llama-server" "${ARGS[@]}" > "$LOG/final-llama.log" 2>&1 < /dev/null &
echo $! > "$LOG/final-llama.pid"
echo "FINAL STARTED pid=$(cat "$LOG/final-llama.pid") args: ${ARGS[*]}"
