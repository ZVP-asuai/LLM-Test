#!/bin/bash
# chain3.sh — CT128-QE-AUDIT: завершение базы 1.7.3 (ТЗ Этапы II–III, VI-задел).
# Рескор/токены/сводка (CPU) -> verify off/high/xhigh (32K) -> lc02 бюджет 6144
# (манифест v2) на 64/256/512K -> тёплый зонд v2 на 512K -> пересводка.
set -u
cd /root/qefinal
echo "CHAIN3_START $(date '+%F %H:%M')"

python3 -I tools/qf_rescore.py /root/qefinal > logs-c3-rescore.log 2>&1
echo "RESCORE_EXIT=$? $(tail -1 logs-c3-rescore.log)"
python3 -I tools/qf_tokstats.py results-ladder-*K/qf-final results-opt-*K/* > logs-c3-tokstats.log 2>&1
echo "TOKSTATS_EXIT=$?"

python3 -I tools/qf_verify.py --engine qf-final --engines engines.json \
  --prompt prompts-32K/lc01-multi-needle-r0.txt --out verify2.json \
  --log logs-verify2-server.log > logs-c3-verify2.log 2>&1
echo "VERIFY2_EXIT=$? $(tail -1 logs-c3-verify2.log)"

python3 -I tools/qf_mk_lc02b.py; echo "MKV2_EXIT=$?"
for W in 65536 262144 524288; do
  K=$((W / 1024))
  python3 -I tools/lc-runner.py --engine qf-final --engines engines.json \
    --tasks "tasks-$W-lc02b.json" --only-tasks lc02-fault-search --no-resume \
    --prompts "prompts-${K}K" --outdir "results-lc02b-${K}K" > "logs-lc02b-${K}K.log" 2>&1
  echo "LC02B_${K}K_EXIT=$? $(grep -oE 'ENGINE_DONE.*' logs-lc02b-${K}K.log | tail -1)"
done

python3 -I tools/qf_warm_probe.py --engine qf-final \
  --prompt prompts-512K/lc01-multi-needle-r0.txt --out probe-warm512-v2.json \
  > logs-c3-warm-v2.log 2>&1
echo "WARMV2_EXIT=$?"

python3 -I tools/qf_tokstats.py results-lc02b-*K/* > logs-c3-tokstats2.log 2>&1
echo "TOKSTATS2_EXIT=$?"
python3 -I tools/qf_summarize.py /root/qefinal > logs-c3-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-c3-summarize.log)"
echo "CHAIN3_DONE $(date '+%F %H:%M')"
