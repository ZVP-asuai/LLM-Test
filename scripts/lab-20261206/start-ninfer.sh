#!/bin/bash
# start-ninfer.sh — NInfer serve Qwen4-35B-A3B UD-IQ4_XS + ngram-таблица + MTP.
# Эксперты MoE в host RAM (--expert-residency host): файл 21.6G на 24G VRAM целиком не влезает.
# Запуск из контейнера: setsid start-ninfer.sh; лог logs/ninfer.log
B=/root/models-dl/ninfer/ninfer-linux-x64-cuda13.4-sm75-80-86-89-120a-bd9571385781
M=/root/models-dl/ninfer-models
pkill -x ninfer-serve 2>/dev/null
sleep 3
cd "$B" || exit 1
setsid ./ninfer-serve "$M/Qwen4-35B-A3B-UD-IQ4_XS-ninfer-v3.ninfer" \
  --ngram-table "$M/Qwen4-35B-A3B-ngram-table-IQ4_NL-ninfer-v3.ninfer" \
  --spec mtp --draft-tokens 2 --expert-residency host --max-context 262144 \
  --host 127.0.0.1 --port 8084 > /root/lab-20261206/logs/ninfer.log 2>&1 &
echo STARTED
