#!/bin/bash
# pl-warmup.sh — прогревочный проб перед лестницей (не анализируется; гасит cold-engine артефакт первого пробa)
set -u
D=/root/qe-lab/results/pl-ladder-20261208
P=/root/qe-lab/prompts/pl-ladder
mkdir -p "$P"
f="$P/pl-warmup.txt"
{ echo "[nonce pl-warmup $(date +%s%N)]"; cat /root/qe-lab/prompts/fill_8k.txt; } > "$f"
python3 /root/qe-lab/final-probe.py single pl-warmup "$f" 256 "$D/probes.jsonl"
rc=$?
echo "$(date -Is) pl-warmup rc=$rc" >> "$D/phases.log"
exit $rc