#!/usr/bin/env bash
# run-s8-comm.sh — Stage 8: comm/PCIe paths (pr56 build, q6, seqs=1, vram8, tp).
# No-peer-access box (2x3080): auto picks host-staged prefill + host decode collectives.
# Configs: base (control, same window), ce (copy-engine prefill), dchost (explicit host decode comm),
#          p2p-attempt (QE_DECODE_COMM=p2p — expect refusal/fallback without peer access; document).
# Probes: 8k x2 (256), 32k x1 (256), 192k x1 (64); texts for identity check.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
PR56=/root/models-dl/QEngine-pr56
SUM=results/s8-summary.txt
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
  QE_DIR="$PR56" bash start-qe.sh "$tag" FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 "$@"
  if ! wait_ready; then
    log "$tag: SERVER_NOT_READY"
    tail -n 8 "/root/qe-lab/$tag/server.log" 2>/dev/null | cut -c1-240 | tee -a "$SUM"
    return 1
  fi
  log "--- comm startup ($tag):"
  grep -m 6 -E "\[comm\]|\[box\]|decode collectives|prefill transfers|peer access" "/root/qe-lab/$tag/server.log" | cut -c1-200 | tee -a "$SUM"
  out="results/$tag.jsonl"
  : > "$out"
  for spec in "8k 256 2" "32k 256 1" "192k 64 1"; do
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
  grep "SpecDecoding" "/root/qe-lab/$tag/server.log" 2>/dev/null | tail -2 | sed 's/.*metrics: //' | cut -c1-130 | tee -a "$SUM"
  log "--- greedy texts ($tag):"
  python3 gen-text.py "$URL" "results/s8-text-${tag#s8-}" prompts/q_ru.txt prompts/q_code.txt prompts/q_reason.txt --maxtok 256 2>&1 | tee -a "$SUM"
  log "######## CONFIG $tag DONE $(date -Is) ########"
}

run_config s8-base
run_config s8-ce FLASH_COMM=ce
run_config s8-dchost QE_DECODE_COMM=host
run_config s8-p2p QE_DECODE_COMM=p2p
log ""
log "--- text diff vs base:"
for cfg in ce dchost p2p; do
  for f in results/s8-text-$cfg/*.txt; do
    b=$(basename "$f")
    if cmp -s "$f" "results/s8-text-base/$b"; then log "  $cfg/$b: EXACT"; else log "  $cfg/$b: DIFFER"; fi
  done
done
log ""
log "S8_DONE $(date -Is)"