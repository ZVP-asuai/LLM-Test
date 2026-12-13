#!/usr/bin/env bash
# /opt/llamacpp/bin/wait-health.sh — ТЗ №6 §8: фактическая готовность модели через API
# (health-эндпоинт, а не только наличие процесса). Вызывается systemd как ExecStartPost.
set -u
PORT="${LLAMA_PORT:-8082}"; HOST="${LLAMA_HOST:-127.0.0.1}"
for i in $(seq 1 150); do
  if curl -sf -m 3 "http://$HOST:$PORT/health" >/dev/null 2>&1; then
    echo "llamacpp: API ready on $HOST:$PORT (wait ${i}x2s)"
    exit 0
  fi
  sleep 2
done
echo "llamacpp: API NOT ready after 300s on $HOST:$PORT" >&2
exit 1
