#!/usr/bin/env bash
# run-s3-sweep.sh — Stage 3 prefill-knob sweep (tp baseline, FLASH_MAX_SEQS=1).
# Per config: stop server, temp guard, restart, ready-wait, startup-log capture,
# prefill probe (8k/192k/255k x2 repeats, max_tokens 16, nonce). ~9 min per config.
# FIX 2026-12-07: bash [ ] has no float compare — nvidia-smi returns "61.47"-style temps;
# take the integer part before comparing.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
SUM=results/s3-summary.txt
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

temp_wait() {
  for i in $(seq 1 10); do
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
    ti=${t%%.*}
    if [ -z "${ti:-}" ] || [ "$ti" -le 66 ] 2>/dev/null; then return 0; fi
    echo "  temp ${t}C > 66C — cooling wait 30s"
    sleep 30
  done
  return 1
}

run_config() {
  tag="$1"; shift
  log ""
  log "######## CONFIG $tag $(date -Is) env: $* ########"
  if ! stop_server; then log "$tag: STOP_SERVER_FAILED"; return 1; fi
  if ! temp_wait; then log "$tag: TEMP_ABORT over 66C"; exit 3; fi
  bash start-qe.sh "$tag" "$@" FLASH_MAX_SEQS=1
  if ! wait_ready; then
    log "$tag: SERVER_NOT_READY"
    tail -n 5 "/root/qe-lab/$tag/server.log" 2>/dev/null | tee -a "$SUM"
    return 1
  fi
  log "--- startup ($tag):"
  grep -m 6 -E "big prefill batches|prefill staging ring|parallel mode|CUDA graphs" "/root/qe-lab/$tag/server.log" | tee -a "$SUM"
  out="results/$tag.jsonl"
  : > "$out"
  for f in 8k 192k 255k; do
    echo "=== probe $f $tag $(date -Is) ==="
    python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_$f.txt" \
      --max-tokens 16 --temperature 0.0 --tag "${tag}-${f}" --out "$out" --repeats 2 --nonce
  done
  log "--- probe results ($tag):"
  cat "$out" | tee -a "$SUM"
  log "######## CONFIG $tag DONE $(date -Is) ########"
}

run_config s3-alias0 FLASH_PFB_ALIAS=0
run_config s3-big16k FLASH_PFB_BIG=16384
run_config s3-big4k FLASH_PFB_BIG=4096
run_config s3-pfx2048 FLASH_PF_STAGE_XMB=2048
run_config s3-nograph FLASH_PFGRAPH_WINDOW=0
log ""
log "SWEEP_DONE $(date -Is)"
