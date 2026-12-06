#!/bin/bash
# start-ud-llama.sh — llama.cpp b12977 + базовая Qwen4 UD-IQ4_XS (общий baseline матрицы).
# MTP-draft Q8_0 (sidecar) и mmproj Q8_0 от ggml-org — общие спутники той же базовой модели.
# Запуск: setsid start-ud-llama.sh; лог — logs/llama-ud.log
pkill -x llama-server 2>/dev/null
sleep 3
cd /opt/llamacpp-b12977/llama-b12977 || exit 1
UD=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977
setsid ./llama-server \
  -m $UD/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf \
  --mmproj /mnt/models-store/Qwen4-variants/ggml-org/Qwen4-35B-A3B-GGUF/mmproj-Qwen4-35B-A3B-Q8_0.gguf \
  --spec-type draft-mtp --spec-draft-model /mnt/models-store/Qwen4-variants/ggml-org/Qwen4-35B-A3B-GGUF/mtp-Qwen4-35B-A3B-Q8_0.gguf \
  --ctx-size 262144 --parallel 1 --fit on --flash-attn on \
  --port 8081 --host 127.0.0.1 > /root/lab-20261206/logs/llama-ud.log 2>&1 &
echo STARTED
