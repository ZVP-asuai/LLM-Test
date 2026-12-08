#!/bin/bash
# Strata full phase: stop QE -> engine update -> launch stock -> probes -> quality -> par2 -> A/B vars
set -u
D=/root/qe-lab/results/final
P=/root/qe-lab/prompts
export PATH=$HOME/.local/bin:$PATH
API=http://127.0.0.1:8080
PROBE=/root/qe-lab/final-probe.py
MP="/mnt/models-store/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U"
LOG=$D/strata-full.log

echo "STRATA_FULL_START $(date -Is)" >> "$LOG"
pkill -f "server/ap[p].py" 2>/dev/null
sleep 8
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader >> "$LOG"
free -m | head -2 >> "$LOG"

echo "=== UPDATE ===" >> "$LOG"
timeout 300 strata update >> "$LOG" 2>&1
echo "UPDATE_EXIT=$? $(date -Is)" >> "$LOG"
strata components engines >> "$LOG" 2>&1

echo "=== LAUNCH STOCK ===" >> "$LOG"
strata launch --model-path "$MP" --family unsloth --model ud-q4_k_xl \
  --context 256k --kv int8 --drafting dflash2 --gpu 0,1 --port 8080 --parallel 2 \
  --vision off --tune skip --access local --yes --no-tui >> "$LOG" 2>&1 &
for w in $(seq 1 120); do
  if curl -s --max-time 3 "$API/v1/models" | grep -q '"data"'; then echo "READY at $(date -Is)" >> "$LOG"; break; fi
  if [ -f "$D/STOP68" ]; then echo "STOP68 abort" >> "$LOG"; exit 3; fi
  sleep 5
done
free -m | head -2 >> "$LOG"

OUT=$D/strata-probes.jsonl
run() {
  if [ -f "$D/STOP68" ]; then echo "STOP68 before $1" >> "$LOG"; return 1; fi
  echo "--- $1 $(date -Is)" >> "$LOG"
  timeout 900 python3 "$PROBE" single "$1" "$2" "$3" "$OUT" "$API" >> "$LOG" 2>&1
  free -m | head -2 | tail -1 >> "$LOG"
  nvidia-smi --query-gpu=index,memory.used,power.draw --format=csv,noheader | tr '\n' ' ' >> "$LOG"; echo >> "$LOG"
}
run st-warmup "$P/fill_8k.txt" 512
run st-8k-r1 "$P/fill_8k.txt" 256
run st-8k-r2 "$P/fill_8k.txt" 256
run st-32k-r1 "$P/fill_32k.txt" 128
run st-32k-r2 "$P/fill_32k.txt" 128
run st-128k-r1 "$P/fill_128k.txt" 64
run st-255k-r1 "$P/fill_255k.txt" 32

timeout 600 python3 "$PROBE" save q-ru "$P/q_ru.txt" 1024 "$D/strata-q_ru.txt" "$API" >> "$LOG" 2>&1
timeout 600 python3 "$PROBE" save q-code "$P/q_code.txt" 512 "$D/strata-q_code.txt" "$API" >> "$LOG" 2>&1

echo "--- par2 $(date -Is)" >> "$LOG"
timeout 600 python3 "$PROBE" par2 st-par "$P/fill_8k.txt" 128 "$OUT" "$API" >> "$LOG" 2>&1

echo "=== STRATA LOGS ===" >> "$LOG"
timeout 30 strata logs 2>&1 | tail -60 >> "$LOG" 2>&1
echo "STRATA_STOCK_DONE $(date -Is)" >> "$LOG"

if [ ! -f "$D/STOP68" ]; then
  echo "=== AB PREFILL VARS ===" >> "$LOG"
  strata launch --restart --model-path "$MP" --family unsloth --model ud-q4_k_xl \
    --context 256k --kv int8 --drafting dflash2 --gpu 0,1 --port 8080 --parallel 2 \
    --vision off --tune skip --access local --yes --no-tui \
    --set STRATA_PREFILL_ROUTED_STREAM=1 --set STRATA_PF_FUSED=1 >> "$LOG" 2>&1 &
  for w in $(seq 1 120); do
    if curl -s --max-time 3 "$API/v1/models" | grep -q '"data"'; then echo "AB_READY at $(date -Is)" >> "$LOG"; break; fi
    if grep -q "STRATA_STOCK_DONE" "$LOG" 2>/dev/null && [ $w -gt 24 ]; then echo "AB_NO_READY give up" >> "$LOG"; break; fi
    sleep 5
  done
  OUT2=$D/strata-ab-probes.jsonl
  runab() {
    if [ -f "$D/STOP68" ]; then return 1; fi
    echo "--- ab-$1 $(date -Is)" >> "$LOG"
    timeout 900 python3 "$PROBE" single "ab-$1" "$2" "$3" "$OUT2" "$API" >> "$LOG" 2>&1
  }
  runab warm "$P/fill_8k.txt" 512
  runab 8k-r1 "$P/fill_8k.txt" 256
  runab 8k-r2 "$P/fill_8k.txt" 256
  runab 32k-r1 "$P/fill_32k.txt" 128
  runab 32k-r2 "$P/fill_32k.txt" 128
  echo "=== AB LOGS (var recognition) ===" >> "$LOG"
  timeout 30 strata logs 2>&1 | grep -iE "STRATA_|routed|fused|unknown|ignored" | tail -20 >> "$LOG" 2>&1
fi
echo "STRATA_FULL_DONE $(date -Is)" >> "$LOG"