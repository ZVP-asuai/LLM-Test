#!/bin/bash
# Фаза B: A/B s3-four (порт 8081) против restored. Холодные nonce-пробы 8K/32K/128K + DFlash2 grep.
cd /root/strata-phase2-20261208
API=http://127.0.0.1:8081
FP=/root/qe-lab/final-probe.py
TS=$(date +%s%N)
for k in 8k 32k 128k; do { echo "s4nonce-$TS-$k"; cat /root/qe-lab/prompts/fill_$k.txt; } > "s4_n$k.txt"; done
{ echo "s4q-$TS"; cat /root/qe-lab/q_reason_math.txt 2>/dev/null || cat /root/q-strata/q_reason_math.txt; } > /dev/null 2>&1
echo "=== S3FOUR 8K COLD ==="; date -Is
python3 "$FP" single s4-8k-cold s4_n8k.txt 512 probes-s3four.jsonl "$API" qwen3.8 2>&1 | tail -1
echo "=== S3FOUR 32K COLD ==="; date -Is
python3 "$FP" single s4-32k-cold s4_n32k.txt 256 probes-s3four.jsonl "$API" qwen3.8 2>&1 | tail -1
echo "=== S3FOUR 128K COLD ==="; date -Is
python3 "$FP" single s4-128k-cold s4_n128k.txt 128 probes-s3four.jsonl "$API" qwen3.8 2>&1 | tail -1
echo "=== S3FOUR DFLASH2/SRV METRICS ==="
grep -E "drafts accepted|session is up|engine 0.1" /var/lib/strata-data/s3four-ab-20261208/server.log | tail -6
echo "=== PHASE_B_DONE ==="; date -Is
