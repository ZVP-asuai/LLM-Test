#!/usr/bin/env bash
# run-s7-warm.sh — Stage 7 part 2: controlled-warmup re-measure of own-tails (a0b8) decode cost.
# Resolves the Stage 3 retraction: s1 decode (173.6) was measured on a fully-warm server, a0b8 ladder
# on fresh servers (~125-130). Protocol here: identical warmup for both configs, then measure.
# Warmup: 3x 8k (maxtok 64) + 3x 32k (maxtok 64), discarded. Measure: 8k x3 (256), 32k x2 (256).
# Stack: pr56 build, q6, seqs=1, vram8, tp. Configs: default (alias on) vs a0b8 (own tails).
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
PR56=/root/models-dl/QEngine-pr56
SUM=results/s7w-summary.txt
: > "$SUM"
log() { echo "$@" | tee -a "$SUM"; }

stop_server() {
  pkill -f "server/app.py" 2>/dev/null
  pkill -f "server/run.sh" 2>/dev/null
  for i in $(seq 1 25); do
    m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
    if [ -n "${m:-}" ] && [ "$m" -lt 2000 ] 2>/dev/null; then return 0; fi
    sleep 3
  done
  return 1
}
wait_ready() {
  for i in $(seq 1 48); do
    if curl -s -m 5 "$URL/models" 2>/dev/null | grep -q object; then return 0; fi
    sleep 10
  done
  return 1
}
cool() {
  lim="$1"
  for i in $(seq 1 10); do
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
    ti=${t%%.*}
    if [ -z "${ti:-}" ] || [ "$ti" -le "$lim" ] 2>/dev/null; then return 0; fi
    echo "  cooling ${t}C > ${lim}C"; sleep 30
  done
  echo "  WARN still ${t}C"
}

run_warm() {
  tag="$1"; shift
  log ""
  log "######## CONFIG $tag $(date -Is) env: $* ########"
  if ! stop_server; then log "$tag: STOP_SERVER_FAILED"; return 1; fi
  cool 62
  QE_DIR="$PR56" bash start-qe.sh "$tag" FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 "$@"
  if ! wait_ready; then
    log "$tag: SERVER_NOT_READY"
    tail -n 8 "/root/qe-lab/$tag/server.log" 2>/dev/null | cut -c1-240 | tee -a "$SUM"
    return 1
  fi
  log "--- warmup ($tag): 3x8k + 3x32k maxtok 64 (discarded)"
  for f in 8k 32k; do
    for r in 1 2 3; do
      cool 62
      python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_$f.txt" \
        --max-tokens 64 --temperature 0.0 --tag "warmup-${tag}-${f}-r$r" --out /tmp/warmup-$tag.jsonl --repeats 1 --nonce > /dev/null 2>&1
    done
  done
  log "--- warmup done $(date -Is); measuring"
  out="results/$tag.jsonl"
  : > "$out"
  for spec in "8k 256 3" "32k 256 2"; do
    set -- $spec
    f="$1"; mt="$2"; rp="$3"
    for r in $(seq 1 "$rp"); do
      cool 62
      echo "=== probe $f rep $r/$rp maxtok=$mt $tag $(date -Is) ==="
      python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_$f.txt" \
        --max-tokens "$mt" --temperature 0.0 --tag "${tag}-${f}-r$r" --out "$out" --repeats 1 --nonce
    done
  done
  log "--- probe results ($tag):"
  cat "$out" | cut -c1-170 | tee -a "$SUM"
  log "--- server-side eval (last 5, $tag):"
  grep "eval time" "/root/qe-lab/$tag/server.log" 2>/dev/null | tail -5 | cut -c1-120 | tee -a "$SUM"
  log "######## CONFIG $tag DONE $(date -Is) ########"
}

run_warm s7w-def
run_warm s7w-a0b8 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
log ""
log "S7W_DONE $(date -Is)"