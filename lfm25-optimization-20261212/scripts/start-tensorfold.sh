#!/usr/bin/env bash
# start-tensorfold.sh v2 — запуск tensorfold-native (движок №2) в CT128. Порт 8082, listen 127.0.0.1 (ТЗ№2).
# Использование: start-tensorfold.sh [--ctx 131072]
set -euo pipefail
LAB=/opt/ct128-lab
BIN=/opt/ct128-lab/tensorfold-native
MODEL=/mnt/models/LFM2.5-24B-A2B-MLX-4bit
LOG=$LAB/logs/tensorfold-server.log
CTX=${1:-131072}
# TF_ARGS — доп. аргументы serve (например, --prompt-cache-gib 8); TF_* env пробрасываются сами
pkill -f tensorfold-native || true; sleep 2
nohup "$BIN" serve "$MODEL" --backend cuda --host 127.0.0.1 --port 8082 --context "$CTX" --parallel 1 ${TF_ARGS:-} > "$LOG" 2>&1 &
echo $! > "$LAB/logs/tensorfold.pid"
for i in $(seq 1 120); do
  curl -fsS -m 3 http://127.0.0.1:8082/v1/models >/dev/null 2>&1 && break
  grep -qiE "error|panic|refused" "$LOG" && { tail -8 "$LOG"; exit 1; }
  sleep 5
done
tail -20 "$LOG"
echo "PID $(cat "$LAB/logs/tensorfold.pid")"
nvidia-smi --query-gpu=memory.used,memory.total,temperature.gpu --format=csv,noheader
