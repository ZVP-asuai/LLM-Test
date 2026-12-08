#!/bin/bash
# KV8 probe chain: wait READY -> warmup -> measured probes -> quality -> parallel -> stats
set -u
D=/root/qe-lab/results/final
P=/root/qe-lab/prompts
OUT=$D/kv8-probes.jsonl
LOG=$D/kv8-probe-chain.log
API=http://127.0.0.1:8080
PROBE=/root/qe-lab/final-probe.py

echo "CHAIN_START $(date -Is)" >> "$LOG"
# wait for server ready (max 10 min)
for w in $(seq 1 120); do
  if curl -s --max-time 3 "$API/v1/models" | grep -q '"data"'; then echo "READY at $(date -Is)" >> "$LOG"; break; fi
  if [ -f "$D/STOP68" ]; then echo "STOP68 abort" >> "$LOG"; exit 3; fi
  sleep 5
done

run() { # tag file maxtok
  if [ -f "$D/STOP68" ]; then echo "STOP68 before $1" >> "$LOG"; return 1; fi
  echo "--- $1 $(date -Is)" >> "$LOG"
  python3 "$PROBE" single "$1" "$2" "$3" "$OUT" "$API" >> "$LOG" 2>&1
}

# warmup (not measured in report)
run warmup-8k "$P/fill_8k.txt" 512
run warmup-8k-b "$P/fill_8k.txt" 256

# measured: 8K x2, 32K x2, 128K x1, 255K x1
run kv8-8k-r1 "$P/fill_8k.txt" 256
run kv8-8k-r2 "$P/fill_8k.txt" 256
run kv8-32k-r1 "$P/fill_32k.txt" 128
run kv8-32k-r2 "$P/fill_32k.txt" 128
run kv8-128k-r1 "$P/fill_128k.txt" 64
run kv8-255k-r1 "$P/fill_255k.txt" 32

# quality saves (cite stage10 for full battery; these for the record)
if [ ! -f "$D/STOP68" ]; then
  python3 "$PROBE" save q-ru "$P/q_ru.txt" 1024 "$D/qe-kv8-q_ru.txt" "$API" >> "$LOG" 2>&1
  python3 "$PROBE" save q-code "$P/q_code.txt" 512 "$D/qe-kv8-q_code.txt" "$API" >> "$LOG" 2>&1
fi

# parallel 2x simultaneous
if [ ! -f "$D/STOP68" ]; then
  echo "--- par2 $(date -Is)" >> "$LOG"
  python3 "$PROBE" par2 kv8-par "$P/fill_8k.txt" 128 "$OUT" "$API" >> "$LOG" 2>&1
fi

# QEngine spec/acceptance stats
echo "=== API STATS ===" >> "$LOG"
curl -s --max-time 5 "$API/api/stats" >> "$LOG" 2>&1
echo "CHAIN_DONE $(date -Is)" >> "$LOG"