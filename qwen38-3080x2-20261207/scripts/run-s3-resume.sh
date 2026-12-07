#!/usr/bin/env bash
# run-s3-resume.sh — Stage 3 sweep resume after 67.25C watchdog kill (20:29).
# Remaining: pfx2048, nograph, alias0-big8k, big16k-frac75. (big4k: partial data kept —
# mechanism-identical to alias0/big16k, all ran 4608-row batches.)
# Heat management: cool to <=62C before each probe size; 255k split into two single-repeat
# calls with cool between; between-config cool to <=64C best effort.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
SUM=results/s3-summary.txt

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

cool() {  # wait until max GPU temp <= $1 C, max 8x30s; warn and continue if still hot
  lim="$1"
  for i in $(seq 1 8); do
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
    ti=${t%%.*}
    if [ -z "${ti:-}" ] || [ "$ti" -le "$lim" ] 2>/dev/null; then return 0; fi
    echo "  cooling: ${t}C > ${lim}C — wait 30s"
    sleep 30
  done
  echo "  WARN: still ${t}C after cooling (limit ${lim}C)"
}

run_config() {
  tag="$1"; shift
  log ""
  log "######## CONFIG $tag $(date -Is) env: $* ########"
  if ! stop_server; then log "$tag: STOP_SERVER_FAILED"; return 1; fi
  cool 64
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
  for f in 8k 192k; do
    cool 62
    echo "=== probe $f $tag $(date -Is) ==="
    python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_$f.txt" \
      --max-tokens 16 --temperature 0.0 --tag "${tag}-${f}" --out "$out" --repeats 2 --nonce
  done
  echo "=== probe 255k rep1 $tag $(date -Is) ==="
  cool 62
  python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_255k.txt" \
    --max-tokens 16 --temperature 0.0 --tag "${tag}-255k" --out "$out" --repeats 1 --nonce
  cool 62
  echo "=== probe 255k rep2 $tag $(date -Is) ==="
  python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file "prompts/fill_255k.txt" \
    --max-tokens 16 --temperature 0.0 --tag "${tag}-255k" --out "$out" --repeats 1 --nonce
  log "--- probe results ($tag):"
  cat "$out" | tee -a "$SUM"
  log "######## CONFIG $tag DONE $(date -Is) ########"
}

run_config s3-pfx2048 FLASH_PF_STAGE_XMB=2048
run_config s3-nograph FLASH_PFGRAPH_WINDOW=0
run_config s3-alias0-big8k FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
run_config s3-big16k-frac75 FLASH_PFB_BIG=16384 FLASH_PFB_ALIAS_FRAC=0.75
log ""
log "RESUME_DONE $(date -Is)"
