#!/bin/bash
# stage6-chain.sh — KV8 (PL 280, без изменений) seqs=1 -> 2 -> 4: рестарт, READY, stage6-пробы
set -u
D=/root/qe-lab/results/stage12

restart() { # <seqs> <logfile>
  local S=$1 LOG=$2 OLD CH i
  OLD=$(pgrep -f "server/app[.]py --host" | head -1)
  if [ -n "$OLD" ]; then
    CH=$(pgrep -P "$OLD" | tr '\n' ' ')
    kill $OLD $CH 2>/dev/null
    sleep 5
  fi
  cd /root/models-dl/QEngine-pr56
  export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
  export FLASH_BOX_REPORT=1 FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
  export FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=$S
  nohup server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" --max-ctx 262144 > "$D/$LOG" 2>&1 &
  echo "RESTART seqs=$S pid=$! $(date -Is)"
  for i in $(seq 1 72); do
    if curl -s -m 3 http://127.0.0.1:8080/v1/models 2>/dev/null | grep -q qwen3.8; then
      echo "READY seqs=$S $(date -Is)"; return 0
    fi
    sleep 5
  done
  echo "NOT READY seqs=$S"; tail -5 "$D/$LOG"; return 1
}

for S in 1 2 4; do
  rm -f "$D/STOP68"
  restart "$S" "qe-kv8-s$S-server.log" || { echo "CHAIN ABORT restart seqs=$S"; exit 1; }
  /root/qe-lab/stage6-probes.sh "s$S" > "$D/st6-s$S.log" 2>&1
  RC=$?
  echo "ST6_S${S}_RC=$RC $(date -Is)"
  [ $RC -ne 0 ] && { echo "CHAIN ABORT probes seqs=$S rc=$RC"; exit 1; }
done
echo "STAGE6_CHAIN_DONE $(date -Is)"