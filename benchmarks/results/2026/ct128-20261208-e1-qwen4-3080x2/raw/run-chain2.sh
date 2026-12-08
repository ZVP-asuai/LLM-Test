#!/bin/bash
# e1-chain2.sh — батарея качества, затем pass2 и pass3 лестницы (E1 closeout)
set -u
E1=/root/e1-3080x2
cd /root/qefinal
echo "CHAIN2_START $(date -Is)"
# 1) батарея 9 заданий (объективных) + 2 субъективных, temp 0
python3 $E1/s10-battery-e1.py --url http://127.0.0.1:8085/v1 --variant qwen4-3080x2-e1 --outdir $E1/battery-3080x2 > $E1/logs-battery.log 2>&1
echo "BATTERY_EXIT=$? $(date -Is)"
tail -3 $E1/logs-battery.log
# 2) pass2 и pass3 лестницы (те же окна, холодный старт на каждое окно)
for P in 2 3; do
  for W in 8192 32768 131072 262144; do
    K=$((W/1024))
    python3 -I tools/lc-runner.py --engine qe174-3080x2 --engines $E1/engines-e1.json \
      --tasks tasks-$W.json --prompts prompts-${K}K \
      --outdir $E1/results-pass$P-${K}K > $E1/logs-pass$P-${K}K.log 2>&1
    echo "PASS${P}_${K}K_EXIT=$? $(date -Is)"
  done
done
date -Is > $E1/chain2.flag
echo "CHAIN2_DONE $(date -Is)"
