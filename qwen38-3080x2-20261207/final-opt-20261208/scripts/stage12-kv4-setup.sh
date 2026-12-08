#!/bin/bash
# stage12-kv4-setup.sh — остановить KV8-сервер, запустить KV4 (FLASH_KV_BITS=4), остальное идентично
set -u
D=/root/qe-lab/results/stage12
OLD=$(pgrep -f "server/app[.]py --host" | head -1)
if [ -n "$OLD" ]; then
  CH=$(pgrep -P "$OLD" | tr '\n' ' ')
  echo "Stopping server PID=$OLD children=$CH"
  # shellcheck disable=SC2086
  kill $OLD $CH 2>/dev/null
  sleep 4
else
  echo "No server found"
fi
cd /root/models-dl/QEngine-pr56
export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
export FLASH_BOX_REPORT=1
export FLASH_NGRAM=q6
export FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
export FLASH_MAX_SEQS=1
export FLASH_KV=vram FLASH_KV_BITS=4
nohup server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" --max-ctx 262144 > "$D/qe-kv4-server.log" 2>&1 &
echo "KV4_SERVER_PID=$!"
echo "KV4_SETUP_DONE $(date -Is)"