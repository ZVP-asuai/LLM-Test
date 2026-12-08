#!/bin/bash
# Фаза A: par2 (8K x2 concurrent) -> 255K cold (nonce-first, запас контекста). Restored server :8080.
R2=/root/strata-phase2-20261208; mkdir -p "$R2"
FP=/root/qe-lab/final-probe.py; API=http://127.0.0.1:8080
cd "$R2"
( for i in $(seq 1 1200); do echo "$(date +%s),$(nvidia-smi --query-gpu=temperature.gpu,power.draw,memory.used,utilization.gpu --format=csv,noheader,nounits | tr '\n' ';')" >> telemetry.csv; sleep 2; done ) &
SAMP=$!
TS=$(date +%s%N)
{ echo "nonce-par2-$TS"; cat /root/qe-lab/prompts/fill_8k.txt; } > n8k-par2.txt
{ echo "nonce-255k-$TS"; cat /root/qe-lab/prompts/fill_255k.txt; } > n255k.txt
echo "=== PAR2 (two concurrent 8K, gen 512) ==="; date -Is
python3 "$FP" par2 s8k-par2 n8k-par2.txt 512 probes-phase2.jsonl "$API" qwen3.8 2>&1 | tail -4
echo "=== 255K COLD (gen 800, prompt~261.2K + 800 < 262144) ==="; date -Is
python3 "$FP" single s255k-cold n255k.txt 800 probes-phase2.jsonl "$API" qwen3.8 2>&1 | tail -2
kill $SAMP 2>/dev/null
echo "=== PHASE_A_DONE ==="; date -Is
grep -E "prompt .* tokens =|^\[strata\] done:" /var/lib/strata-data/strata-restored-20261208/server.log | tail -4
