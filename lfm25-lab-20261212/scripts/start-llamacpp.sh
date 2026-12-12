#!/usr/bin/env bash
# start-llamacpp.sh — запуск llama-server (движок №1) в CT128. Порт 8081 (listen 0.0.0.0).
# Использование: start-llamacpp.sh [KV_TYPE]   (KV_TYPE: f16|q8_0|q4_0)
set -euo pipefail
LAB=/opt/ct128-lab; BIN=$LAB/llamacpp
GGUF=/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf
KV=${1:-f16}
LOG=$LAB/logs/llamacpp-server.log
export LD_LIBRARY_PATH="$BIN:${LD_LIBRARY_PATH:-}"
export CUDA_VISIBLE_DEVICES=0
pkill -f llama-server || true; sleep 2
# FA: LFM2.5 гибридная архитектура; включаем -fa (движок сам откажется, если не поддерживается)
nohup "$BIN/llama-server" \
  -m "$GGUF" -ngl 99 -c 131072 -fa on \
  -b 2048 -ub 2048 \
  $( [ "$KV" != f16 ] && echo "-ctk $KV -ctv $KV" ) \
  --load-mode mlock --host 0.0.0.0 --port 8081 \
  --parallel 1 --temp 0.0 > "$LOG" 2>&1 &
echo $! > "$LAB/logs/llamacpp.pid"
for i in $(seq 1 120); do
  curl -fsS -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && break
  grep -qiE "error|failed" "$LOG" && { tail -5 "$LOG"; exit 1; }
  sleep 5
done
tail -20 "$LOG"
echo "PID $(cat "$LAB/logs/llamacpp.pid"); ждём модели слоты..."; sleep 5
nvidia-smi --query-gpu=memory.used,memory.total,temperature.gpu --format=csv,noheader
