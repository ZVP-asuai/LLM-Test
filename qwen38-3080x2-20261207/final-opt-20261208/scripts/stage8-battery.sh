#!/bin/bash
# stage8-battery.sh <cold|warm> — финальная методологическая лестница (ETAп 8 ТЗ)
# Long-gen промпты: needle-задача + анализ >=500 слов => decode >= 256 токенов (ТЗ §12)
# max_tokens=800; на 255K: prompt ~261272 + 800 = 262072 < 262144 (запас ~70)
set -u
MODE=$1
D=/root/qe-lab/results/stage12
P=/root/qe-lab/prompts/s8-$MODE
J=$D/s8-$MODE-probes.jsonl
mkdir -p "$P"

INSTR='

ДОПОЛНИТЕЛЬНО: после краткого ответа напиши подробный анализ всего текста выше (не менее 500 слов): основные темы, стиль изложения, повторяющиеся элементы, чем текст начинается и чем заканчивается.'

cooldown() {
  local i t
  for i in $(seq 1 90); do
    [ -f "$D/STOP68" ] && { echo "ABORT STOP68"; exit 9; }
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -rn | head -1)
    awk -v a="$t" 'BEGIN{exit !(a<=50)}' && return 0
    sleep 5
  done
  echo "COOLDOWN TIMEOUT"; exit 8
}

run_probe() {
  local tag=$1 src=$2 rc
  [ -f "$D/STOP68" ] && { echo "ABORT STOP68 before $tag"; exit 9; }
  local f="$P/${tag}.txt"
  { echo "[nonce $tag $(date +%s%N)]"; cat "/root/qe-lab/prompts/$src"; printf '%s' "$INSTR"; } > "$f"
  cooldown
  [ -f "$D/STOP68" ] && { echo "ABORT STOP68 before $tag"; exit 9; }
  echo "--- PROBE $tag $(date -Is)"
  python3 /root/qe-lab/final-probe.py single "$tag" "$f" 800 "$J" 2>&1 | tail -1
  rc=${PIPESTATUS[0]}
  echo "--- DONE $tag rc=$rc $(date -Is)"
}

echo "=== STAGE8 BATTERY mode=$MODE $(date -Is) ==="
nvidia-smi --query-gpu=index,power.limit,temperature.gpu --format=csv,noheader
run_probe "s8$MODE-warmup" fill_8k.txt
if [ "$MODE" = "cold" ]; then
  run_probe "s8c-8k-r1" fill_8k.txt
  run_probe "s8c-32k-r1" fill_32k.txt
  run_probe "s8c-64k-r1" fill_64k.txt
  run_probe "s8c-128k-r1" fill_128k.txt
  run_probe "s8c-192k-r1" fill_192k.txt
  run_probe "s8c-255k-r1" fill_255k.txt
else
  for r in 1 2 3; do run_probe "s8w-8k-r$r" fill_8k.txt; done
  for r in 1 2 3; do run_probe "s8w-32k-r$r" fill_32k.txt; done
  for r in 1 2; do run_probe "s8w-64k-r$r" fill_64k.txt; done
  for r in 1 2; do run_probe "s8w-128k-r$r" fill_128k.txt; done
  for r in 1 2; do run_probe "s8w-192k-r$r" fill_192k.txt; done
  for r in 1 2; do run_probe "s8w-255k-r$r" fill_255k.txt; done
fi
echo "=== STAGE8 mode=$MODE END $(date -Is) ==="
nvidia-smi --query-gpu=index,power.limit,temperature.gpu --format=csv,noheader
echo "STAGE8_DONE $MODE $(date -Is)"