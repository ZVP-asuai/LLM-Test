#!/usr/bin/env bash
# /etc/llamacpp/start-llamacpp.sh — ТЗ №6 §2/§8: запуск llama-server с ОКОНЧАТЕЛЬНОЙ конфигурацией.
# Источник переменных — /etc/llamacpp/llamacpp.env (systemd EnvironmentFile).
# Изменение параметров запуска (§2) допускается только по отдельному решению владельца.
set -euo pipefail
: "${LLAMA_MODEL:?LLAMA_MODEL is not set}"; : "${LLAMA_PORT:?LLAMA_PORT is not set}"
HOST="${LLAMA_HOST:-127.0.0.1}"
ARGS=( -m "$LLAMA_MODEL" -ngl 99 -c 131072 -fa on -b 4096 -ub 4096
       -ctk f16 -ctv f16 --parallel 1 --load-mode mlock --fit off
       --cache-ram 8192 --ctx-checkpoints 32 --checkpoint-min-step 8192 --cache-idle-slots
       --host "$HOST" --port "$LLAMA_PORT" )
[ -n "${LLAMA_API_KEY:-}" ] && ARGS+=( --api-key "$LLAMA_API_KEY" )
[ -n "${LLAMA_EXTRA:-}" ] && ARGS+=( ${LLAMA_EXTRA} )
exec /opt/llamacpp/llama-server "${ARGS[@]}"
