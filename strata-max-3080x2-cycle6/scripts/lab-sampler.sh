#!/bin/bash
# lab-sampler.sh <SECS> <NAME> [PID] — запустить в CT128 секундный сборник роли lab (чтение GPU, cgroup, потоков PID).
# Пишет в /root/strata-research-20261208/c6/data/<NAME>.jsonl внутри CT128; привязан к CPU 36 (не входит в набор ядер движка
# ни исходной сборки, ни PIN). Ничего не меняет и запросов не шлёт.
SECS=$1; NAME=$2; PID=${3:-0}
D6=/root/strata-research-20261208/c6
bash "$(dirname "$0")/../tools/ct128.sh" --stdin "bash -s" <<REMOTE
echo "LAB_SAMPLER_START \$(date +%T) name=$NAME secs=$SECS pid=$PID"
taskset -c 36 python3 $D6/c6-sample.py --role lab --secs $SECS --pid $PID --out $D6/data/$NAME.jsonl
echo "LAB_SAMPLER_END \$(date +%T) lines=\$(wc -l < $D6/data/$NAME.jsonl)"
REMOTE
