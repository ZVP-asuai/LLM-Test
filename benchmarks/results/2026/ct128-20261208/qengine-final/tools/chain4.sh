#!/bin/bash
# chain4.sh — CT128-QE-AUDIT Этап V: A/B 1.7.3 vs 1.7.4 (меняется только версия
# движка) + Этап VI (тёплый KV на 1.7.4). ПУСК после CHAIN3/verify2b.
set -u
cd /root/qefinal
echo "CHAIN4_START $(date '+%F %H:%M')"

python3 -I tools/qf_fixcfg.py "results-lc02b-*" 2>&1 | tail -5
echo "FIXCFG_EXIT=$?"

# контрольная батарея исправлений на 1.7.3
python3 -I tools/qf_release_tests.py --engine qf-final --engines engines.json \
  --out release-173.json > logs-rel173.log 2>&1
echo "REL173_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel173.log | tail -1)"

# одиночный запрос A/B: 1.7.4 на 32/128/512K, те же tasks/prompts, 2 повтора
for K in 32 128 512; do
  python3 -I tools/lc-runner.py --engine qf174 --engines engines-174.json \
    --tasks "tasks-$((K*1024)).json" --prompts "prompts-${K}K" \
    --outdir "results-ab174-${K}K" > "logs-ab174-${K}K.log" 2>&1
  echo "AB174_${K}K_EXIT=$? $(grep -oE 'ENGINE_DONE.*' logs-ab174-${K}K.log | tail -1)"
done

python3 -I tools/qf_tokstats.py results-ab174-*K/* > logs-c4-tokstats.log 2>&1
echo "TOKSTATS_EXIT=$?"

# паспорт 1.7.4 + off/high/xhigh
python3 -I tools/qf_verify.py --engine qf174 --engines engines-174.json \
  --prompt prompts-32K/lc01-multi-needle-r0.txt --out verify174.json \
  --log logs-verify174-server.log > logs-rel-verify174.log 2>&1
echo "VERIFY174_EXIT=$? $(tail -1 logs-rel-verify174.log)"

# батарея исправлений на 1.7.4
python3 -I tools/qf_release_tests.py --engine qf174 --engines engines-174.json \
  --out release-174.json > logs-rel174.log 2>&1
echo "REL174_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel174.log | tail -1)"

# параллелизм 1/2/4/8 на обеих версиях (пропатченный FLASH_MAX_SEQS, ctx 16K)
for SPEC in "qf-final engines.json" "qf174 engines-174.json"; do
  set -- $SPEC
  for C in 1 2 4 8; do
    python3 -I tools/qf_par_probe.py --engine "$1" --engines "$2" \
      --prompt prompts-8K/lc01-multi-needle-r0.txt --conc "$C" \
      --out "par-$1-$C.json" > "logs-par-$1-$C.log" 2>&1
    echo "PAR_${1}_${C}_EXIT=$? $(tail -1 logs-par-$1-$C.log | head -c 160)"
  done
done

# тёплый KV v2 на 1.7.4 (Этап VI, сравнение с 1.7.3)
python3 -I tools/qf_warm_probe.py --engine qf174 --engines engines-174.json \
  --prompt prompts-512K/lc01-multi-needle-r0.txt \
  --out probe-warm512-v2-174.json > logs-warm174.log 2>&1
echo "WARM174_EXIT=$?"

python3 -I tools/qf_fixcfg.py "results-ab174-*" 2>&1 | tail -3
python3 -I tools/qf_summarize.py /root/qefinal > logs-c4-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-c4-summarize.log)"
echo "CHAIN4_DONE $(date '+%F %H:%M')"
