#!/bin/bash
# dl-q4kxl.sh — докачка UD-Q4_K_XL (2 шарда) + mmproj-BF16 для Qwen4-35B-A3B в CT128.
# models-store примонтирован ro, поэтому грузим на диск контейнера в /root/models-dl.
# Запуск из контейнера: setsid dl-q4kxl.sh (лог — logs/dl-q4kxl.log)
mkdir -p /root/models-dl/UD-Q4_K_XL /root/lab-20261206/logs
B=https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main
aria2c -x8 -s8 -c -d /root/models-dl/UD-Q4_K_XL \
  "$B/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf" \
  "$B/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf" \
  "$B/mmproj-BF16.gguf" > /root/lab-20261206/logs/dl-q4kxl.log 2>&1
echo EXIT=$? >> /root/lab-20261206/logs/dl-q4kxl.log
