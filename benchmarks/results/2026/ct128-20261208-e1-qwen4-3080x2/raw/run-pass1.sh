#!/bin/bash
# e1-pass1.sh — лестница E1: 8K/32K/128K/256K, прогон 1 (холодный старт сервера на каждое окно, методика CT131/qf-final)
set -u
cd /root/qefinal
E1=/root/e1-3080x2
echo "PASS1_START $(date -Is)"
for W in 8192 32768 131072 262144; do
  K=$((W/1024))
  python3 -I tools/lc-runner.py --engine qe174-3080x2 --engines $E1/engines-e1.json \
    --tasks tasks-$W.json --prompts prompts-${K}K \
    --outdir $E1/results-pass1-${K}K > $E1/logs-pass1-${K}K.log 2>&1
  echo "PASS1_${K}K_EXIT=$? $(date -Is)"
done
date -Is > $E1/pass1.flag
echo "PASS1_DONE $(date -Is)"
