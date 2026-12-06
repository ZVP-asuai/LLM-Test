#!/bin/bash
# start-ud-512k.sh — llama.cpp b12977 + UD-IQ4_XS, верхняя точка контекста (лестница 256K/384K/512K).
# ctx 524288, KV в q8_0 (fp16 KV на 512K не влезает); MTP-draft и mmproj — общие спутники ggml-org.
# Запуск из контейнера: setsid start-ud-512k.sh; лог — logs/llama-ud-512k.log
pkill -x llama-server 2>/dev/null
sleep 3
cd /opt/llamacpp-b12977/llama-b12977 || exit 1
UD=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977
setsid ./llama-server \
  -m $UD/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf \
  --mmproj /mnt/models-store/Qwen4-variants/ggml-org/Qwen4-35B-A3B-GGUF/mmproj-Qwen4-35B-A3B-Q8_0.gguf \
  --spec-type draft-mtp --spec-draft-model /mnt/models-store/Qwen4-variants/ggml-org/Qwen4-35B-A3B-GGUF/mtp-Qwen4-35B-A3B-Q8_0.gguf \
  --ctx-size 524288 --cache-type-k q8_0 --cache-type-v q8_0 --parallel 1 --fit on --flash-attn on \
  --port 8081 --host 127.0.0.1 > /root/lab-20261206/logs/llama-ud-512k.log 2>&1 &
echo STARTED
