#!/usr/bin/env bash
# run-ladder.sh TAG [MAXTOK] [REPEATS] — context-ladder benchmark against the already-running QEngine server.
# Tag-specific jsonl + telemetry files (no cross-run corruption). Greedy, --nonce for full cold prefill each repeat.
# Stages 2+ reuse this: restart the server with the config under test, then: ./run-ladder.sh s2-pp
set -uo pipefail
cd /root/qe-lab
TAG="${1:?usage: run-ladder.sh TAG [MAXTOK] [REPEATS]}"; MAXTOK="${2:-256}"; REPEATS="${3:-3}"
mkdir -p results
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
OUT=results/${TAG}.jsonl
: > "$OUT"
nvidia-smi --query-gpu=timestamp,index,power.draw,temperature.gpu,clocks.sm,utilization.gpu,memory.used --format=csv,noheader -l 5 > "results/${TAG}-telemetry.csv" 2>&1 &
TEL=$!
for f in 8k 32k 64k 128k 192k 255k; do
  echo "=== $f $(date -Is) ==="
  python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_$f.txt" \
    --max-tokens "$MAXTOK" --temperature 0.0 --tag "${TAG}-${f}" --out "$OUT" --repeats "$REPEATS" --nonce
done
kill $TEL 2>/dev/null
echo "DONE $(date -Is)"