#!/usr/bin/env bash
# run-s10.sh <cand|stock|kv4> — Stage 10 quality gate: start the server variant, run the battery, stop the server.
# cand  = production candidate: pr56 build + FLASH_NGRAM=q6 + own-tails PFB + seqs1 + KV vram + spec defaults
# stock = control: QEngine-174 clean build, stock defaults (ngram auto->int8, FP8 KV vram, default PFB/seqs)
# kv4   = cand + FLASH_KV_BITS=4 (stage6 adoption check: quality equivalence of the 4-bit KV cache)
# Both with FLASH_ATTN_CHUNK=1 (reproducible comparisons) and --vision 1.
set -uo pipefail
VAR="${1:?usage: run-s10.sh cand|stock}"
cd /root/qe-lab
MODEL="/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1"
OUT="/root/qe-lab/results/s10/$VAR"
URL=http://127.0.0.1:8080/v1
mkdir -p "$OUT"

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
log() { echo "$@" | tee -a "$OUT/run.log"; }

log "######## S10 $VAR $(date -Is) ########"
pkill -f "server/app.py" 2>/dev/null; pkill -f "server/run.sh" 2>/dev/null
for i in $(seq 1 25); do
  m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  if [ -n "${m:-}" ] && [ "$m" -lt 2000 ] 2>/dev/null; then break; fi
  sleep 3
done
cool 62

export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
export FLASH_BOX_REPORT=1 FLASH_ATTN_CHUNK=1
if [ "$VAR" = "cand" ]; then
  QE_DIR=/root/models-dl/QEngine-pr56
  export FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_MAX_SEQS=1 FLASH_KV=vram
  log "--- variant cand: pr56 + q6 ngram + own-tails PFB + seqs1 + KV vram"
elif [ "$VAR" = "kv4" ]; then
  QE_DIR=/root/models-dl/QEngine-pr56
  export FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_MAX_SEQS=1 FLASH_KV=vram FLASH_KV_BITS=4
  log "--- variant kv4: cand + FLASH_KV_BITS=4 (stage6 adoption check)"
else
  QE_DIR=/root/models-dl/QEngine-174
  log "--- variant stock: QEngine-174 defaults (ngram auto->int8, FP8 KV, default PFB/seqs)"
fi
TAG="s10-$VAR"
WORK="/root/qe-lab/$TAG"; mkdir -p "$WORK"

cd "$QE_DIR"
nohup server/run.sh 8080 --model "$MODEL" --max-ctx 262144 --vision 1 > "$WORK/server.log" 2>&1 &
log "--- server starting ($QE_DIR --vision 1), waiting ready"
READY=0
for i in $(seq 1 60); do
  if curl -s -m 5 "$URL/models" 2>/dev/null | grep -q object; then READY=1; break; fi
  sleep 10
done
if [ "$READY" != "1" ]; then
  log "$VAR: SERVER_NOT_READY"
  tail -n 10 "$WORK/server.log" | cut -c1-220 | tee -a "$OUT/run.log"
  exit 1
fi
log "--- server ready $(date -Is)"
grep -iE "vision|ngram|kv pool|context:|slots|parallel mode" "$WORK/server.log" | head -10 | cut -c1-200 | tee -a "$OUT/run.log"

cool 62
python3 /root/qe-lab/s10-battery.py --url "$URL" --variant "$VAR" --outdir "$OUT" 2>&1 | tail -40 | tee -a "$OUT/run.log"
log "--- battery finished $(date -Is)"

pkill -f "server/app.py" 2>/dev/null; pkill -f "server/run.sh" 2>/dev/null
sleep 3
log "S10_${VAR}_DONE $(date -Is)"