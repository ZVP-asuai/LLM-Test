#!/usr/bin/env bash
# run-s11-stability.sh [minutes=60] — Stage 11: long stability run on the production-candidate config.
# Config: pr56 + FLASH_NGRAM=q6 + own-tails PFB (ALIAS=0 BIG=8192) + seqs1 + KV vram + spec defaults.
# Production defaults (no FLASH_ATTN_CHUNK). Telemetry CSV every 10s; workload cycles 8k/32k/64k/192k;
# cool to 62C before heavy probes; TZ hard stop 68C enforced by temp-watchdog (separate process).
set -uo pipefail
MIN="${1:-60}"
cd /root/qe-lab
MODEL="/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1"
OUT=/root/qe-lab/results/s11
URL=http://127.0.0.1:8080/v1
mkdir -p "$OUT"
: > "$OUT/telemetry.csv"
: > "$OUT/workload.jsonl"
log() { echo "$@" | tee -a "$OUT/run.log"; }

cool() {
  lim="$1"
  # ci (not i): bash functions share globals — `for i` here clobbered the workload counter i
  for ci in $(seq 1 10); do
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
    ti=${t%%.*}
    if [ -z "${ti:-}" ] || [ "$ti" -le "$lim" ] 2>/dev/null; then return 0; fi
    echo "  cooling ${t}C > ${lim}C"; sleep 30
  done
  echo "  WARN still ${t}C"
}

# telemetry collector
trap 'kill "$TEL_PID" 2>/dev/null' EXIT
(
  while true; do
    ts=$(date -Is)
    temps=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits 2>/dev/null | tr '\n' ',' | sed 's/,$//')
    powers=$(nvidia-smi --query-gpu=power.draw --format=csv,noheader,nounits 2>/dev/null | tr '\n' ',' | sed 's/,$//')
    util=$(nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,nounits 2>/dev/null | tr '\n' ',' | sed 's/,$//')
    mem=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | tr '\n' ',' | sed 's/,$//')
    echo "$ts,$temps,$powers,$util,$mem" >> "$OUT/telemetry.csv"
    sleep 10
  done
) &
TEL_PID=$!

log "######## S11 STABILITY ${MIN}min $(date -Is) ########"
pkill -f "server/app.py" 2>/dev/null; pkill -f "server/run.sh" 2>/dev/null
for i in $(seq 1 25); do
  m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 | tr -d " ")
  if [ -n "${m:-}" ] && [ "$m" -lt 2000 ] 2>/dev/null; then break; fi
  sleep 3
done
cool 62

QE_DIR=/root/models-dl/QEngine-pr56
export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
export FLASH_BOX_REPORT=1 FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_MAX_SEQS=1 FLASH_KV=vram
TAG=s11
WORK="/root/qe-lab/$TAG"; mkdir -p "$WORK"
cd "$QE_DIR"
nohup server/run.sh 8080 --model "$MODEL" --max-ctx 262144 > "$WORK/server.log" 2>&1 &
log "--- server starting, waiting ready"
READY=0
for i in $(seq 1 60); do
  if curl -s -m 5 "$URL/models" 2>/dev/null | grep -q object; then READY=1; break; fi
  sleep 10
done
if [ "$READY" != "1" ]; then
  log "SERVER_NOT_READY"; tail -n 10 "$WORK/server.log" | cut -c1-220 | tee -a "$OUT/run.log"
  kill "$TEL_PID" 2>/dev/null; exit 1
fi
log "--- server ready $(date -Is); workload start"

END=$(( $(date +%s) + MIN * 60 ))
i=0
while [ "$(date +%s)" -lt "$END" ]; do
  i=$((i + 1))
  case $(( i % 6 )) in
    1) P=fill_8k.txt;  MT=256; HEAVY=0 ;;
    2) P=fill_32k.txt; MT=128; HEAVY=0 ;;
    3) P=fill_8k.txt;  MT=256; HEAVY=0 ;;
    4) P=fill_64k.txt; MT=64;  HEAVY=1 ;;
    5) P=fill_8k.txt;  MT=256; HEAVY=0 ;;
    0) P=fill_192k.txt; MT=32; HEAVY=1 ;;
  esac
  [ "$HEAVY" = "1" ] && cool 62
  python3 /root/qe-lab/bench-qe.py --url "$URL" --model qwen3.8-flash-next-qengine \
    --prompt-file "/root/qe-lab/prompts/$P" --max-tokens "$MT" --temperature 0.0 \
    --tag "s11-$i-$P" --out "$OUT/workload.jsonl" --repeats 1 --nonce >> "$OUT/run.log" 2>&1
  rc=$?
  if [ "$rc" != "0" ]; then log "--- request $i FAILED rc=$rc $(date -Is)"; fi
done
log "--- workload done $(date -Is), requests=$i"

sleep 2
kill "$TEL_PID" 2>/dev/null
pkill -f "server/app.py" 2>/dev/null; pkill -f "server/run.sh" 2>/dev/null

# telemetry summary (fields: ts,t1,t2,p1,p2,u1,u2,m1,m2)
log "--- telemetry summary:"
awk -F, 'NR>1 && $1 ~ /^[0-9]/ {
  n++;
  for (i=2; i<=3; i++) { ti=$i+0; if (ti>tmax) tmax=ti; tsumT+=ti }
  for (i=4; i<=5; i++) { pi=$i+0; if (pi>pmax) pmax=pi; tsumP+=pi }
} END {
  if (n>0) printf "samples=%d maxT=%.1f maxP=%.0f avgT=%.1f avgP=%.0f\n", n, tmax, pmax, tsumT/(2*n), tsumP/(2*n)
  else print "no telemetry samples"
}' "$OUT/telemetry.csv" | tee -a "$OUT/run.log"
grep -c '"prefill_tok_s"' "$OUT/workload.jsonl" 2>/dev/null | tee -a "$OUT/run.log"
log "S11_DONE requests=$i $(date -Is)"