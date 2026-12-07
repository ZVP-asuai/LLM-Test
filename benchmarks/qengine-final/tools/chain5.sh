#!/bin/bash
# chain5.sh — финальные батареи исправлений (v2: streaming-стопы, точный
# фильтр OOM) на обеих версиях движка + пересводка. ПУСК после verify2c.
set -u
cd /root/qefinal
echo "CHAIN5_START $(date '+%F %H:%M')"
mv -f release-174.json release-174-v1.json 2>/dev/null || true
python3 -I tools/qf_release_tests.py --engine qf-final --engines engines.json \
  --out release-173.json > logs-rel173c.log 2>&1
echo "REL173C_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel173c.log | tail -1)"
python3 -I tools/qf_release_tests.py --engine qf174 --engines engines-174.json \
  --out release-174.json > logs-rel174c.log 2>&1
echo "REL174C_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel174c.log | tail -1)"
python3 -I tools/qf_summarize.py /root/qefinal > logs-c5-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-c5-summarize.log)"
echo "CHAIN5_DONE $(date '+%F %H:%M')" > chain5.flag
