#!/bin/bash
# chain4b.sh — дозавершение Этапа V (chain4 оборвался на unset $C_EXIT до
# параллелизма): батарея 1.7.3 исправленным скриптом, par 1/2/4/8 на обеих
# версиях, тёплый KV v2 на 1.7.4, затем маркировка CHAIN4_DONE для glue.
set -u
cd /root/qefinal
echo "CHAIN4B_START $(date '+%F %H:%M')"

python3 -I tools/qf_release_tests.py --engine qf-final --engines engines.json \
  --out release-173.json > logs-rel173b.log 2>&1
echo "REL173B_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel173b.log | tail -1)"

for SPEC in "qf-final engines.json" "qf174 engines-174.json"; do
  set -- $SPEC
  for C in 1 2 4 8; do
    python3 -I tools/qf_par_probe.py --engine "$1" --engines "$2" \
      --prompt prompts-8K/lc01-multi-needle-r0.txt --conc "$C" \
      --out "par-$1-$C.json" > "logs-par-$1-$C.log" 2>&1
    echo "PAR_${1}_${C}_EXIT=$? $(tail -1 logs-par-$1-$C.log | head -c 160)"
  done
done

python3 -I tools/qf_warm_probe.py --engine qf174 --engines engines-174.json \
  --prompt prompts-512K/lc01-multi-needle-r0.txt \
  --out probe-warm512-v2-174.json > logs-warm174.log 2>&1
echo "WARM174_EXIT=$?"

python3 -I tools/qf_fixcfg.py "results-ab174-*" 2>&1 | tail -3
echo "CHAIN4_DONE $(date '+%F %H:%M')" >> logs-chain4.log
python3 -I tools/qf_summarize.py /root/qefinal > logs-c4b-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-c4b-summarize.log)"
echo "CHAIN4B_DONE $(date '+%F %H:%M')"
