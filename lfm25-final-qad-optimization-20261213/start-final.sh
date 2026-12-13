#!/usr/bin/env bash
# start-final.sh — ТЗ №5: воспроизводимый запуск ОКОНЧАТЕЛЬНОЙ конфигурации.
# Отличия от CTRL ТЗ №4: -b/-ub 4096 (prefill +8%/+6% на 64K/124K) и явно зафиксированные
# штатные механизмы кэширования b13171. Значения согласованы с final-config.env; откат — rollback.md.
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs

MODEL="${FINAL_MODEL:-/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf}"
B="${FINAL_B:-4096}"; UB="${FINAL_UB:-4096}"
CRAM="${FINAL_CRAM:-8192}"; CTXCP="${FINAL_CTXCP:-32}"; CMS="${FINAL_CMS:-8192}"
IDLE="${FINAL_IDLE:-on}"
THREADS="${FINAL_THREADS:-}"
PORT="${FINAL_PORT:-8081}"

pkill -f 'llama-serve[r]' 2>/dev/null || true; sleep 2
ARGS=( -m "$MODEL" -ngl 99 -c 131072 -fa on -b "$B" -ub "$UB"
       -ctk f16 -ctv f16 --parallel 1 --load-mode mlock --fit off
       --cache-ram "$CRAM" --ctx-checkpoints "$CTXCP" --checkpoint-min-step "$CMS"
       --host 127.0.0.1 --port "$PORT" )
[ "$IDLE" = "on" ] && ARGS+=( --cache-idle-slots )
[ "$IDLE" = "off" ] && ARGS+=( --no-cache-idle-slots )
[ -n "$THREADS" ] && ARGS+=( -t "$THREADS" )
nohup "$LAB/llamacpp/llama-server" "${ARGS[@]}" > "$LOG/final5-llama.log" 2>&1 < /dev/null &
echo $! > "$LOG/final5-llama.pid"
echo "FINAL5 STARTED pid=$(cat "$LOG/final5-llama.pid") args: ${ARGS[*]}"
