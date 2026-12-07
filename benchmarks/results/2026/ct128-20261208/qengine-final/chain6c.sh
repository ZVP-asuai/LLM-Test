#!/bin/bash
# chain6c.sh — батарея v5: stop-секвенция "КРАЙ" (точка срабатывала и внутри
# reasoning, обрывая think до видимого ответа). Финальная итерация.
set -u
cd /root/qefinal
echo "CHAIN6C_START $(date '+%F %H:%M')"
python3 -I tools/qf_release_tests.py --engine qf-final --engines engines.json \
  --out release-173.json > logs-rel173e.log 2>&1
echo "REL173E_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel173e.log | tail -1)"
python3 -I tools/qf_release_tests.py --engine qf174 --engines engines-174.json \
  --out release-174.json > logs-rel174e.log 2>&1
echo "REL174E_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel174e.log | tail -1)"
python3 -I tools/qf_summarize.py /root/qefinal > logs-c6c-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-c6c-summarize.log)"
echo "CHAIN6C_DONE $(date '+%F %H:%M')" > chain6c.flag
