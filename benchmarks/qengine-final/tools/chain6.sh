#!/bin/bash
# chain6.sh — финальные батареи v4: stop-тесты на детерминированном арифм.
# запросе со стоп "." ("###"/"КРАЙ" модель не произносила в low-effort),
# фильтр нулевого счётчика "0 instantiate OOM". Порядок: 1.7.3 -> 1.7.4.
set -u
cd /root/qefinal
echo "CHAIN6_START $(date '+%F %H:%M')"
python3 -I tools/qf_release_tests.py --engine qf-final --engines engines.json \
  --out release-173.json > logs-rel173d.log 2>&1
echo "REL173D_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel173d.log | tail -1)"
python3 -I tools/qf_release_tests.py --engine qf174 --engines engines-174.json \
  --out release-174.json > logs-rel174d.log 2>&1
echo "REL174D_EXIT=$? $(grep -oE 'RELEASE.*' logs-rel174d.log | tail -1)"
python3 -I tools/qf_summarize.py /root/qefinal > logs-c6-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-c6-summarize.log)"
echo "CHAIN6_DONE $(date '+%F %H:%M')" > chain6.flag
echo "$(date '+%F %H:%M')" > chain6b.flag
