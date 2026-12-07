#!/usr/bin/env bash
# run-s1.sh — Stage 1 clean baseline ladder: 6 context sizes x 3 repeats.
# Config under test = the running server (auto->tp, KV FP8 in VRAM, MTP+Lookup, FLASH_MAX_SEQS=1, stock Expert Cache, ctx 262144).
# Greedy (temperature 0), max_tokens 256, --nonce so every repeat is a full cold prefill (no cached-prefix reuse).
set -uo pipefail
cd /root/qe-lab
mkdir -p results
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
OUT=results/s1-base.jsonl
: > "$OUT"
nvidia-smi --query-gpu=timestamp,index,power.draw,temperature.gpu,clocks.sm,utilization.gpu,memory.used --format=csv,noheader -l 5 > results/s1-base-telemetry.csv 2>&1 &
TEL=$!
for f in 8k 32k 64k 128k 192k 255k; do
  echo "=== $f $(date -Is) ==="
  python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_$f.txt" \
    --max-tokens 256 --temperature 0.0 --tag "s1-$f" --out "$OUT" --repeats 3 --nonce
done
kill $TEL 2>/dev/null
echo "DONE $(date -Is)"