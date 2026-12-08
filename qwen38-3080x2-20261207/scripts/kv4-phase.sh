#!/bin/bash
# KV4 phase: stop KV8 server, restart with FLASH_KV_BITS=4, same probe set
set -u
D=/root/qe-lab/results/final
P=/root/qe-lab/prompts
OUT=$D/kv4-probes.jsonl
LOG=$D/kv4-phase.log
API=http://127.0.0.1:8080
PROBE=/root/qe-lab/final-probe.py

echo "KV4_PHASE_START $(date -Is)" >> "$LOG"
free -m | head -2 >> "$LOG"
pkill -f "server/ap[p].py" 2>/dev/null
sleep 8
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader >> "$LOG"

cd /root/models-dl/QEngine-pr56
export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
export FLASH_BOX_REPORT=1
export FLASH_NGRAM=q6
export FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
export FLASH_MAX_SEQS=1
export FLASH_KV=vram FLASH_KV_BITS=4
nohup server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" --max-ctx 262144 > "$D/qe-kv4-server.log" 2>&1 &
echo "KV4_SERVER_PID=$!" >> "$LOG"

for w in $(seq 1 120); do
  if curl -s --max-time 3 "$API/v1/models" | grep -q '"data"'; then echo "READY at $(date -Is)" >> "$LOG"; break; fi
  if [ -f "$D/STOP68" ]; then echo "STOP68 abort" >> "$LOG"; exit 3; fi
  sleep 5
done

run() {
  if [ -f "$D/STOP68" ]; then echo "STOP68 before $1" >> "$LOG"; return 1; fi
  echo "--- $1 $(date -Is)" >> "$LOG"
  python3 "$PROBE" single "$1" "$2" "$3" "$OUT" "$API" >> "$LOG" 2>&1
  free -m | head -2 | tail -1 >> "$LOG"
  nvidia-smi --query-gpu=index,memory.used --format=csv,noheader | tr '\n' ' ' >> "$LOG"; echo >> "$LOG"
}

run warmup-8k "$P/fill_8k.txt" 512
run kv4-8k-r1 "$P/fill_8k.txt" 256
run kv4-8k-r2 "$P/fill_8k.txt" 256
run kv4-32k-r1 "$P/fill_32k.txt" 128
run kv4-32k-r2 "$P/fill_32k.txt" 128
run kv4-128k-r1 "$P/fill_128k.txt" 64
echo "=== API STATS ===" >> "$LOG"
curl -s --max-time 5 "$API/api/stats" >> "$LOG" 2>&1
echo "KV4_DONE $(date -Is)" >> "$LOG"