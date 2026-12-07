#!/bin/bash
# chain8.sh — батарея v6: stop проверяется на видимом ответе после
# принудительного закрытия think (thinking_budget=3), т.к. стоп-слова
# действуют и на текст reasoning. Старт после chain7.flag (подтверждение A/B).
set -u
cd /root/qefinal
until [ -f chain7.flag ]; do sleep 30; done
echo "CHAIN8_START $(date '+%F %H:%M')"
python3 -I tools/qf_release_tests.py --engine qf-final --engines engines.json \
  --out release-173.json > logs-rel173f.log 2>&1
echo "REL173F_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel173f.log | tail -1)"
python3 -I tools/qf_release_tests.py --engine qf174 --engines engines-174.json \
  --out release-174.json > logs-rel174f.log 2>&1
echo "REL174F_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel174f.log | tail -1)"
python3 -I tools/qf_summarize.py /root/qefinal > logs-c8-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-c8-summarize.log)"
python3 -I tools/qf_ab.py > ab-table.txt 2>&1
echo "AB_EXIT=$?"
python3 -I tools/qf_report.py qf-summary.json REPORT.html > ladder-table.md 2>&1
echo "REPORT_EXIT=$?"
echo "CHAIN8_DONE $(date '+%F %H:%M')" > chain8.flag
