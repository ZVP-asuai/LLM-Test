#!/usr/bin/env bash
# start5.sh — ТЗ №5: запуск QAD Q4_0 (CTRL §3) с env-переопределениями этапов.
# Неизменяемые: -ngl 99 -c 131072 -fa on -ctk/-ctv f16 --load-mode mlock --fit off, PL 300 Вт (вне скрипта).
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs
MODEL="${LC_MODEL:-/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf}"
B=${LC_B:-2048}; UB=${LC_UB:-2048}
T=${LC_T:-}; TB=${LC_TB:-}
PAR=${LC_PARALLEL:-1}
CRAM=${LC_CRAM:-}; CTXCP=${LC_CTXCP:-}; CMS=${LC_CMS:-}; IDLE=${LC_IDLE:-}
KVUPS=${LC_KVUPS:-}; KVU=${LC_KVU:-}
PORT=${PORT:-8081}
echo "TZ5_START $(date -Iseconds)"
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 2
ARGS=( -m "$MODEL" -ngl 99 -c 131072 -fa on -b "$B" -ub "$UB"
       -ctk f16 -ctv f16 --parallel "$PAR" --load-mode mlock --fit off
       --host 127.0.0.1 --port "$PORT" )
[ -n "$CRAM" ] && ARGS+=( --cache-ram "$CRAM" )
[ -n "$CTXCP" ] && ARGS+=( --ctx-checkpoints "$CTXCP" )
[ -n "$CMS" ] && ARGS+=( --checkpoint-min-step "$CMS" )
if [ -n "$IDLE" ]; then
  if [ "$IDLE" = "0" ]; then ARGS+=( --no-cache-idle-slots ); else ARGS+=( --cache-idle-slots ); fi
fi
[ -n "$KVUPS" ] && ARGS+=( --kv-unified-per-slot "$KVUPS" )
[ "$KVU" = "1" ] && ARGS+=( --kv-unified )
[ -n "$T" ] && ARGS+=( -t "$T" )
[ -n "$TB" ] && ARGS+=( -tb "$TB" )
[ -n "${LC_EXTRA:-}" ] && ARGS+=( $LC_EXTRA )
echo "TZ5_ARGS ${ARGS[*]}"
nohup "$LAB/llamacpp/llama-server" "${ARGS[@]}" > "$LOG/tz5-llama.log" 2>&1 < /dev/null &
echo $! > "$LOG/tz5-llama.pid"
echo "TZ5_STARTED pid=$(cat "$LOG/tz5-llama.pid")"
