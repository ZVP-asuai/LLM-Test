#!/usr/bin/env bash
# run-s5-ab.sh — Stage 5b-3: A/B FLASH_NGRAM int8 vs q6 on the pr56 (PR#56) build.
# Sequential (two servers cannot share the 2x3080): per config — startup capture, probes, greedy texts.
# Probe protocol mirrors s4c: 8k x2 (maxtok 256), 32k x2 (256), 192k x1 (64); cool 62 before each repeat.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
PR56=/root/models-dl/QEngine-pr56
SUM=results/s5-summary.txt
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
  QE_DIR="$PR56" bash start-qe.sh "$tag" "$@"
  if ! wait_ready; then
    log "$tag: SERVER_NOT_READY"
    tail -n 8 "/root/qe-lab/$tag/server.log" 2>/dev/null | cut -c1-240 | tee -a "$SUM"
    return 1
  fi
  log "--- startup ($tag):"
  grep -m 12 -E "ngram|expert budget|GPU0 expert|GPU1 expert|RAM plan|archive|parallel mode|context:" "/root/qe-lab/$tag/server.log" | cut -c1-240 | tee -a "$SUM"
  log "--- RSS ($tag): $(ps -o rss= -p $(cat /root/qe-lab/$tag/server.pid) 2>/dev/null | awk "{printf \"%.1f GB\", \$1/1048576}")"
  out="results/$tag.jsonl"
  : > "$out"
  for spec in "8k 256 2" "32k 256 2" "192k 64 1"; do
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
  log "--- greedy texts ($tag):"
  python3 gen-text.py "$URL" "results/s5-text-${tag#s5-}" prompts/q_ru.txt prompts/q_code.txt prompts/q_reason.txt --maxtok 256 2>&1 | tee -a "$SUM"
  log "######## CONFIG $tag DONE $(date -Is) ########"
}

run_config s5-int8 FLASH_MAX_SEQS=1 FLASH_NGRAM=int8
run_config s5-q6 FLASH_MAX_SEQS=1 FLASH_NGRAM=q6
log ""
log "--- text diff (int8 vs q6):"
for f in results/s5-text-int8/*.txt; do
  b=$(basename "$f")
  if cmp -s "$f" "results/s5-text-q6/$b"; then log "  $b: EXACT MATCH"; else log "  $b: DIFFER ($(stat -c%s "$f") vs $(stat -c%s "results/s5-text-q6/$b") bytes)"; fi
done
log ""
log "AB5_DONE $(date -Is)"