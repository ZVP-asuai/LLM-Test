#!/bin/bash
# chain7.sh — подтверждение A/B по правилу ТЗ >5% (energy_j 32K code-small
# -7.3% при идентичных мощности/времени): повтор окна 32K на обеих версиях в
# свежий каталог results-ab174-conf32K (raw оригиналов не трогает). Стартует
# после chain6c.flag, чтобы не делить GPU.
set -u
cd /root/qefinal
until [ -f chain6c.flag ]; do sleep 30; done
echo "CHAIN7_START $(date '+%F %H:%M')"
python3 -I tools/lc-runner.py --engine qf-final --engines engines.json \
  --tasks tasks-32768.json --prompts prompts-32K \
  --outdir results-ab174-conf32K > logs-conf173.log 2>&1
echo "CONF173_EXIT=$? $(grep -oE 'ENGINE_DONE.*' logs-conf173.log | tail -1)"
python3 -I tools/lc-runner.py --engine qf174 --engines engines-174.json \
  --tasks tasks-32768.json --prompts prompts-32K \
  --outdir results-ab174-conf32K > logs-conf174.log 2>&1
echo "CONF174_EXIT=$? $(grep -oE 'ENGINE_DONE.*' logs-conf174.log | tail -1)"
python3 -I tools/qf_summarize.py /root/qefinal > logs-c7-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-c7-summarize.log)"
python3 -I tools/qf_ab.py > ab-table.txt 2>&1
echo "CHAIN7_DONE $(date '+%F %H:%M')" > chain7.flag
