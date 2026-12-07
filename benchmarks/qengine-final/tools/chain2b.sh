#!/bin/bash
# chain2b.sh — дополнение к chain2: opt-руки и тёплый диалог на РЕАЛЬНО работающем
# максимуме 512K (в 512K один повтор lc02 truncated по budget max_tokens — сам
# движок работает: 7/8 finish=stop, OOM/CUDA нет).
set -u
cd /root/qefinal
echo "CHAIN2B_START $(date +%H:%M)"
for ENG in qf-mtp qf-kvfp8; do
  python3 -I tools/lc-runner.py --engine "$ENG" --engines engines.json \
    --tasks tasks-524288.json --prompts prompts-512K \
    --outdir "results-opt-$ENG-512K" > "logs-opt-$ENG-512K.log" 2>&1
  echo "OPT_${ENG}_512K_EXIT=$? $(grep -oE 'ENGINE_DONE.*' logs-opt-$ENG-512K.log | tail -1)"
done
python3 -I tools/qf_warm_probe.py --engine qf-final \
  --prompt prompts-512K/lc01-multi-needle-r0.txt --out probe-warm-512.json > logs-warm512-1.log 2>&1
echo "WARM512_1_EXIT=$?"
python3 -I tools/qf_warm_probe.py --engine qf-final \
  --prompt prompts-512K/lc01-multi-needle-r1.txt --out probe-warm-512-r1.json > logs-warm512-2.log 2>&1
echo "WARM512_2_EXIT=$?"
python3 -I tools/qf_tokstats.py results-opt-*512K/* > logs-tokstats2.log 2>&1
echo "TOKSTATS2_EXIT=$?"
echo "CHAIN2B_DONE $(date +%H:%M)"
