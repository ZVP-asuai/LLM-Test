#!/usr/bin/env bash
# run-ngram-spot.sh — проверка ngram-mod на РЕАЛИСТИЧНОМ контенте (needle-документы, sampling 0.1/50/1.05):
# synthetic-тест B дал +128% decode, но там повторяющийся текст. Здесь сравнение wall_s с ctrl.
# Плюс контроль: A на synthetic снова (идентичность вывода уже доказана в матрице).
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs
pkill -f 'bin/llama-server' 2>/dev/null; sleep 2
for i in $(seq 1 45); do
  U=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)
  [ "${U:-99999}" -lt 2000 ] 2>/dev/null && break
  sleep 2
done
LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=ngram-mod bash $LAB/lab/start-llamacpp.sh f16 > $LOG/start-spot.log 2>&1 || { echo START_FAIL; exit 3; }
BENCH_CFG=ctrl-specmod BENCH_TESTS="A" bash $LAB/lab/bench.sh llamacpp http://127.0.0.1:8081/v1 2
BENCH_CFG=ctrl-specmod Q2_TESTS="Q64-needles unittest" bash $LAB/lab/quality2.sh llamacpp http://127.0.0.1:8081/v1
pkill -f 'bin/llama-server'
echo NGRAM_SPOT_DONE
