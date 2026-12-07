#!/usr/bin/env bash
# run-s4-confirm.sh — Stage 4 clean confirmation (no background load).
# Resolves: (1) seqs2/4 -28% prefill anomaly (ran during HOST q6 conversion),
# (2) decode noise across slot counts.
# Configs: seqs1 (control), seqs2, seqs8.
# Probes: 8k x3 (maxtok 256), 32k x2 (256), 192k x2 (64); cool 62 before EVERY repeat.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
SUM=results/s4c-summary.txt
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

run_config() {
  tag="$1"; shift
  log ""
  log "######## CONFIG $tag $(date -Is) env: $* ########"
  if ! stop_server; then log "$tag: STOP_SERVER_FAILED"; return 1; fi
  cool 62
  bash start-qe.sh "$tag" "$@"
  if ! wait_ready; then
    log "$tag: SERVER_NOT_READY"
    tail -n 8 "/root/qe-lab/$tag/server.log" 2>/dev/null | cut -c1-240 | tee -a "$SUM"
    return 1
  fi
  log "--- startup ($tag):"
  grep -m 10 -E "expert budget|context: requested|GPU0 expert|GPU1 expert|lend|slots|parallel mode" "/root/qe-lab/$tag/server.log" | cut -c1-240 | tee -a "$SUM"
  out="results/$tag.jsonl"
  : > "$out"
  for spec in "8k 256 3" "32k 256 2" "192k 64 2"; do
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
  cat "$out" | cut -c1-200 | tee -a "$SUM"
  log "######## CONFIG $tag DONE $(date -Is) ########"
}

run_config s4c-seqs1 FLASH_MAX_SEQS=1
run_config s4c-seqs2 FLASH_MAX_SEQS=2
run_config s4c-seqs8 FLASH_MAX_SEQS=8
log ""
log "CONFIRM_DONE $(date -Is)"