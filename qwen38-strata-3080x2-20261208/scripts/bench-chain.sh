#!/bin/bash
# Бенч-цепочка восстановленной Strata (2xRTX3080, PL 260W). Пробы: warmup, 8K/32K/128K cold (nonce-first), 8K warm (cache).
cd /root/strata-restored-20261208
P=/root/qe-lab/prompts
U=http://127.0.0.1:8080/v1
M="${MODEL_NAME:-qwen3.8-flash-next}"
TS=$(date +%s)
# телеметрия 2s
( for i in $(seq 1 600); do
    echo "$(date +%s),$(nvidia-smi --query-gpu=temperature.gpu,power.draw,memory.used,clocks.sm,utilization.gpu --format=csv,noheader,nounits | tr '\n' ';')" >> telemetry.csv
    sleep 2
  done ) &
SAMP=$!
# nonce-файлы (bust prefix cache)
for k in 8k 32k 128k; do { echo "nonce-$TS-$k-$(head -c 8 /dev/urandom | od -An -tx1 | tr -d ' \n')"; cat "$P/fill_$k.txt"; } > "/tmp/nfill_$k.txt"; done
echo "=== models ==="; curl -s -m 5 "$U/models" | head -c 200; echo
run() { echo "=== PROBE $1 ==="; python3 /root/qe-lab/bench-qe.py --url "$U" --model "$M" --prompt-file "$2" --max-tokens "$3" --tag "$1" --out probes.jsonl 2>&1 | tail -3; }
run warmup "$P/fill_8k.txt" 32
run s8k-cold "/tmp/nfill_8k.txt" 512
run s32k-cold "/tmp/nfill_32k.txt" 256
run s128k-cold "/tmp/nfill_128k.txt" 128
run s8k-warm "$P/fill_8k.txt" 256
kill $SAMP 2>/dev/null
echo "=== DONE ==="; date -Is
