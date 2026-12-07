#!/bin/bash
# chain1b.sh — перезапуск ladder с исправленной телеметрией (energie/temp/PCIe).
set -u
cd /root/qefinal
echo "CHAIN1B_START $(date +%H:%M)"
for W in 8192 16384 32768 65536 131072 196608 262144 393216 524288; do
  K=$((W/1024))
  python3 -I tools/lc-runner.py --engine qf-final --engines engines.json \
    --tasks "tasks-$W.json" --prompts "prompts-${K}K" \
    --outdir "results-ladder-${K}K" > "logs-ladder-${K}K.log" 2>&1
  echo "LADDER_${K}K_EXIT=$? $(grep -oE 'ENGINE_DONE.*' logs-ladder-${K}K.log | tail -1)"
done
echo "CHAIN1B_DONE $(date +%H:%M)"
