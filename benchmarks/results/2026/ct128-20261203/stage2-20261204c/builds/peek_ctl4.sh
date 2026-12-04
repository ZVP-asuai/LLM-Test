#!/bin/bash
# peek_ctl4.sh — Control 0.1.74: ignore_eos / min_tokens в API; вид финального куска SSE; ход прогона и очереди сборки
cd /var/lib/strata-data/ct128-lab-20261204/stage2/ctl/strata-control-0.1.74-linux-x86_64 || exit 2
echo "--- ignore_eos / min_tokens"
grep -rn -E 'ignore_eos|min_tokens|"n_predict|max_tokens' serve/server_parts/openai_api.py | cut -c1-200 | head -n 30
grep -rn -E 'ignore_eos|min_tokens' serve/server.py serve/server_parts/core.py | cut -c1-200 | head -n 20
echo "--- run"
date +%H:%M:%S
grep -E '^(RESULT|MODE|SESSION|GUARD|COMPLETE)' /ct128-lab-20261203/logs/stage2-20261204c-pre-0173.log | tail -n 5 | cut -c1-200
cat /ct128-lab-20261203/logs/stage2-20261204c-batch.log | cut -c1-200
echo "--- build queue"
cat /var/lib/strata-data/ct128-lab-20261204/stage2/build-queue-20261204a.log 2>/dev/null | cut -c1-200
