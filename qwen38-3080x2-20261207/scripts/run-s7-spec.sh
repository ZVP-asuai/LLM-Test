#!/usr/bin/env bash
# run-s7-spec.sh — Stage 7: speculative decoding sweep (pr56 build, q6, seqs=1, vram8, tp).
# Configs: base (CONF=1 K=3 lookup on), conf0k3 (fixed width), K=1/2/4/5 (CONF=0),
#          nolookup (CONF=1, lookup off), nospec (MTP_K=0 + lookup off = pure autoregressive).
# Probes: 8k x3 (maxtok 256), 32k x1 (256); SpecDecoding stats captured from server.log per config.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
PR56=/root/models-dl/QEngine-pr56
SUM=results/s7-summary.txt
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
spec_stats() {
  # $1 = tag: print SpecDecoding lines of that server log
  grep "SpecDecoding" "/root/qe-lab/$1/server.log" 2>/dev/null | sed 's/.*metrics: //' | cut -c1-150
}

run_config() {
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
  log "--- spec startup ($tag):"
  grep -m 4 -iE "MTP|lookup|draft|spec" "/root/qe-lab/$tag/server.log" | cut -c1-200 | tee -a "$SUM"
  out="results/$tag.jsonl"
  : > "$out"
  for spec in "8k 256 3" "32k 256 1"; do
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
  log "--- SpecDecoding ($tag):"
  spec_stats "$tag" | tee -a "$SUM"
  log "######## CONFIG $tag DONE $(date -Is) ########"
}

run_config s7-base
run_config s7-conf0k3 FLASH_MTP_CONF=0
run_config s7-k1 FLASH_MTP_CONF=0 FLASH_MTP_K=1
run_config s7-k2 FLASH_MTP_CONF=0 FLASH_MTP_K=2
run_config s7-k4 FLASH_MTP_CONF=0 FLASH_MTP_K=4
run_config s7-k5 FLASH_MTP_CONF=0 FLASH_MTP_K=5
run_config s7-nolookup FLASH_LOOKUP=0
run_config s7-nospec FLASH_MTP_K=0 FLASH_LOOKUP=0
log ""
log "S7_DONE $(date -Is)"