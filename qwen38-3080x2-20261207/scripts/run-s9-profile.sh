#!/usr/bin/env bash
# run-s9-profile.sh — Stage 9: nsys profiling of the production-candidate server under a representative workload.
# Attaches nsys to the RUNNING server (no restart), traces cuda+osrt for 45 s while bench probes run.
# Then nsys stats summary: kernel time vs memcpy vs gaps -> bottleneck identification.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL=qwen3.8-flash-next-qengine
PR56=/root/models-dl/QEngine-pr56
NSYS=/usr/local/cuda-13.5/bin/nsys
SUM=results/s9-summary.txt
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

TAG=s9-prof
log "######## CONFIG $TAG $(date -Is) ########"
if ! stop_server; then log "$TAG: STOP_SERVER_FAILED"; exit 1; fi
cool 62
# Production-candidate stack: pr56 build, q6 ngram, a0b8 own tails, seqs=1, vram8, tp, spec defaults
QE_DIR="$PR56" bash start-qe.sh "$TAG" FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
if ! wait_ready; then
  log "$TAG: SERVER_NOT_READY"
  tail -n 8 "/root/qe-lab/$TAG/server.log" 2>/dev/null | cut -c1-240 | tee -a "$SUM"
  exit 1
fi
PID=$(cat "/root/qe-lab/$TAG/server.pid")
log "--- server PID $PID; warmup 1x8k (graphs)"
cool 62
python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file prompts/fill_8k.txt \
  --max-tokens 64 --temperature 0.0 --tag warmup --out /tmp/s9-warm.jsonl --repeats 1 --nonce > /dev/null 2>&1

log "--- nsys attach (45 s) + concurrent workload: 32k prefill x2 + 192k prefill x1"
# workload in background: 32k x2 (maxtok 64) then 192k x1 (maxtok 32) — prefill-heavy representative mix
(
  python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file prompts/fill_32k.txt \
    --max-tokens 64 --temperature 0.0 --tag s9-w32a --out /tmp/s9-w1.jsonl --repeats 1 --nonce > /dev/null 2>&1
  python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file prompts/fill_32k.txt \
    --max-tokens 64 --temperature 0.0 --tag s9-w32b --out /tmp/s9-w2.jsonl --repeats 1 --nonce > /dev/null 2>&1
  python3 bench-qe.py --url "$URL" --model "$MODEL" --prompt-file prompts/fill_192k.txt \
    --max-tokens 32 --temperature 0.0 --tag s9-w192 --out /tmp/s9-w3.jsonl --repeats 1 --nonce > /dev/null 2>&1
) &
WPID=$!
sleep 3
"$NSYS" profile --pid "$PID" -o "/root/qe-lab/results/s9-trace" --trace=cuda,osrt --sample=none --duration=45 --force-overwrite=true > /dev/null 2>&1
log "--- nsys done $(date -Is); waiting workload"
wait "$WPID" 2>/dev/null
log "--- workload done $(date -Is)"

log "--- nsys stats (cuda_gpu_kern_sum top 15):"
"$NSYS" stats --report cuda_gpu_kern_sum --format csv "/root/qe-lab/results/s9-trace.nsys-rep" 2>/dev/null | head -16 | tee -a "$SUM"
log "--- nsys stats (cuda_gpu_mem_time_sum):"
"$NSYS" stats --report cuda_gpu_mem_time_sum --format csv "/root/qe-lab/results/s9-trace.nsys-rep" 2>/dev/null | head -10 | tee -a "$SUM"
log "--- nsys stats (cuda_api_sum top 10):"
"$NSYS" stats --report cuda_api_sum --format csv "/root/qe-lab/results/s9-trace.nsys-rep" 2>/dev/null | head -11 | tee -a "$SUM"
log ""
log "S9_DONE $(date -Is)"