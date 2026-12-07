#!/usr/bin/env bash
# run-s3-tail.sh — 192k/255k x3 for s3-full-a0b8 (winner config) with cool-to-60C
# between EVERY repeat (the no-cool ladder hit 68.69C TZ hard stop at 192k, 21:10).
# Appends 6 records to results/s3-full-a0b8.jsonl (repeat index stays 0 per call — noted).
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
TAG=s3-full-a0b8
OUT=results/${TAG}.jsonl
SUM=results/s3-summary.txt
log() { echo "$@" | tee -a "$SUM"; }

cool() {
  lim="$1"
  for i in $(seq 1 10); do
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
    ti=${t%%.*}
    if [ -z "${ti:-}" ] || [ "$ti" -le "$lim" ] 2>/dev/null; then return 0; fi
    echo "  cooling ${t}C > ${lim}C"; sleep 30
  done
  echo "  WARN still ${t}C after cooling"
}

if ! curl -s -m 5 "$URL/models" 2>/dev/null | grep -q object; then log "$TAG tail: SERVER_DEAD"; exit 1; fi

nvidia-smi --query-gpu=timestamp,index,power.draw,temperature.gpu,clocks.sm,utilization.gpu,memory.used --format=csv,noheader -l 5 > "results/${TAG}-tail-telemetry.csv" 2>&1 &
TEL=$!
trap 'kill $TEL 2>/dev/null' EXIT

cool 58
for f in 192k 255k; do
  for rep in 0 1 2; do
    cool 60
    echo "=== $f rep$rep $TAG $(date -Is) ==="
    python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_$f.txt" \
      --max-tokens 256 --temperature 0.0 --tag "${TAG}-$f" --out "$OUT" --repeats 1 --nonce
  done
done
kill $TEL 2>/dev/null
log "TAIL_DONE $(date -Is)"
