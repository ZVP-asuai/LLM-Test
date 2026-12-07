#!/usr/bin/env bash
# run-s3-ladder.sh — full ladder (8k-255k x3, max_tokens 256, Stage 1 protocol) for the
# winner config alias0-big8k (FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192). Tag s3-full-a0b8.
set -uo pipefail
cd /root/qe-lab
URL=http://127.0.0.1:8080/v1
TAG=s3-full-a0b8
SUM=results/s3-summary.txt
log() { echo "$@" | tee -a "$SUM"; }

pkill -f "server/app.py" 2>/dev/null
pkill -f "server/run.sh" 2>/dev/null
for i in $(seq 1 25); do
  m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  if [ -n "${m:-}" ] && [ "$m" -lt 2000 ] 2>/dev/null; then break; fi
  sleep 3
done
for i in $(seq 1 8); do
  t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  ti=${t%%.*}
  if [ -z "${ti:-}" ] || [ "$ti" -le 62 ] 2>/dev/null; then break; fi
  echo "cooling ${t}C"; sleep 30
done
bash start-qe.sh "$TAG" FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_MAX_SEQS=1
READY=0
for i in $(seq 1 48); do
  if curl -s -m 5 "$URL/models" 2>/dev/null | grep -q object; then READY=1; break; fi
  sleep 10
done
if [ "$READY" != "1" ]; then log "$TAG: SERVER_NOT_READY"; exit 1; fi
log "######## CONFIG $TAG FULL LADDER $(date -Is) env: FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 ########"
grep -m 4 -E "big prefill batches|prefill staging ring|expert budget.*groups|parallel mode" "/root/qe-lab/$TAG/server.log" | cut -c1-240 | tee -a "$SUM"
bash run-ladder.sh "$TAG" 256 3
log "LADDER_DONE $(date -Is)"
