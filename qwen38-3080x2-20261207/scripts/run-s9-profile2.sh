#!/usr/bin/env bash
# run-s9-profile2.sh — Stage 9 v2: nsys session-based profiling (launch/start/stop).
# --pid attach is not supported by nsys 2026.5.2 CLI; session workflow instead.
# Server (re)starts under nsys launch; collection window covers the probe workload; server survives.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
MODEL="/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1"
PR56=/root/models-dl/QEngine-pr56
NSYS=/usr/local/cuda-13.5/bin/nsys
SESS=s9p
OUT=/root/qe-lab/results/s9-trace
SUM=/root/qe-lab/results/s9-summary.txt
log() { echo "$@" | tee -a "$SUM"; }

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

: > "$SUM"
log ""
log "######## NSYS SESSION PROFILE $(date -Is) ########"
pkill -f "server/app.py" 2>/dev/null; pkill -f "server/run.sh" 2>/dev/null
"$NSYS" sessions list 2>/dev/null | head -3
for i in $(seq 1 25); do
  m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  if [ -n "${m:-}" ] && [ "$m" -lt 2000 ] 2>/dev/null; then break; fi
  sleep 3
done
cool 62

TAG=s9p
WORK=/root/qe-lab/$TAG
mkdir -p "$WORK"
LOG="$WORK/server.log"
log "######## CONFIG $TAG $(date -Is) ########"

cd "$PR56"
export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
export FLASH_BOX_REPORT=1 FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
nohup "$NSYS" launch --session-new="$SESS" --trace=cuda --cuda-graph-trace=node server/run.sh 8080 --model "$MODEL" --max-ctx 262144 > "$LOG" 2>&1 &
LPID=$!
log "--- nsys launch PID $LPID; waiting ready"
READY=0
for i in $(seq 1 48); do
  if curl -s -m 5 "$URL/models" 2>/dev/null | grep -q object; then READY=1; break; fi
  sleep 10
done
if [ "$READY" != "1" ]; then log "$TAG: SERVER_NOT_READY"; tail -n 8 "$LOG" | cut -c1-240 | tee -a "$SUM"; exit 1; fi
log "--- server ready $(date -Is)"

log "--- warmup 1x8k (graphs)"
cool 62
python3 /root/qe-lab/bench-qe.py --url "$URL" --model qwen3.8-flash-next-qengine --prompt-file /root/qe-lab/prompts/fill_8k.txt \
  --max-tokens 64 --temperature 0.0 --tag warmup --out /tmp/s9-warm.jsonl --repeats 1 --nonce > /dev/null 2>&1

log "--- nsys start (collection on)"
"$NSYS" start --session="$SESS" --sample=none -o "$OUT" --force-overwrite=true 2>&1 | tail -2 | tee -a "$SUM"

log "--- workload: 32k x2 (64) + 8k x2 (256) + 192k x1 (32)"
for spec in "32k 64 2" "8k 256 2" "192k 32 1"; do
  set -- $spec
  f="$1"; mt="$2"; rp="$3"
  for r in $(seq 1 "$rp"); do
    cool 62
    python3 /root/qe-lab/bench-qe.py --url "$URL" --model qwen3.8-flash-next-qengine --prompt-file "/root/qe-lab/prompts/fill_$f.txt" \
      --max-tokens "$mt" --temperature 0.0 --tag "s9w-${f}-r$r" --out /tmp/s9-work.jsonl --repeats 1 --nonce 2>/dev/null | tail -1
  done
done
log "--- workload done $(date -Is); nsys stop"
"$NSYS" stop --session="$SESS" 2>&1 | tail -3 | tee -a "$SUM"
sleep 5
ls -la "$OUT"* 2>/dev/null | tee -a "$SUM"

log "--- nsys stats (cuda_gpu_kern_sum top 15):"
"$NSYS" stats --report cuda_gpu_kern_sum --format csv "$OUT.nsys-rep" 2>/dev/null | head -16 | tee -a "$SUM"
log "--- nsys stats (cuda_gpu_mem_time_sum):"
"$NSYS" stats --report cuda_gpu_mem_time_sum --format csv "$OUT.nsys-rep" 2>/dev/null | head -10 | tee -a "$SUM"
log "--- nsys stats (cuda_api_sum top 10):"
"$NSYS" stats --report cuda_api_sum --format csv "$OUT.nsys-rep" 2>/dev/null | head -11 | tee -a "$SUM"
log ""
log "--- cleanup: stopping profiled server (stage10 will start its own)"
pkill -f "server/app.py" 2>/dev/null; pkill -f "server/run.sh" 2>/dev/null
sleep 5
nvidia-smi --query-gpu=memory.used,temperature.gpu --format=csv,noheader 2>/dev/null | tee -a "$SUM"
log "S9V2_DONE $(date -Is)"