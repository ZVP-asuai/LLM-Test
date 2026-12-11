#!/bin/bash
# run-cfinal.sh -- контрольный замер финального профиля (8K + 512K) + тест prefix-кэша.
cd /root/q4lab || exit 2
echo "=== cfinal control speed $(date -Is) ==="
Q4_ADD="{\"FLASH_MAX_SEQS\": \"2\"}" python3 rsweep.py cfinal 260 8192,520000
echo "=== prefix cache test ==="
python3 -I prefix_test.py
echo "=== cfinal all done $(date -Is) ==="
echo CFINAL_DONE
