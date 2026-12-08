#!/bin/bash
# pl-battery.sh <mode> — лестница 8K..255K при текущем PL, уникальный nonce на каждый проб
# (каждый проб = честный холодный prefill; decode >= 256 токенов по ТЗ §12)
# v2: float-safe температурные сравнения (драйвер отдаёт "33.88", не "33")
set -u
M=$1
D=/root/qe-lab/results/stage12
P=/root/qe-lab/prompts/pl$M
J=$D/pl${M}-probes.jsonl
mkdir -p "$P"

cooldown() {
  local i t
  for i in $(seq 1 90); do
    [ -f "$D/STOP68" ] && { echo "ABORT STOP68 (temp >= 68C)"; exit 9; }
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -rn | head -1)
    awk -v a="$t" 'BEGIN{exit !(a<=50)}' && return 0
    sleep 5
  done
  echo "COOLDOWN TIMEOUT after 450s (t=$t)"; exit 8
}

run_probe() {
  local tag=$1 src=$2
  [ -f "$D/STOP68" ] && { echo "ABORT STOP68 before $tag"; exit 9; }
  local f="$P/${tag}.txt"
  # nonce В НАЧАЛЕ: блоки prefix-кеша сравниваются с начала; суффикс его не сбивает (проверено на 320W)
  { echo "[nonce $tag $(date +%s%N)]"; cat "/root/qe-lab/prompts/$src"; } > "$f"
  cooldown
  [ -f "$D/STOP68" ] && { echo "ABORT STOP68 before $tag"; exit 9; }
  echo "--- PROBE $tag $(date -Is)"
  python3 /root/qe-lab/final-probe.py single "$tag" "$f" 256 "$J" 2>&1
  echo "--- DONE $tag rc=$? $(date -Is)"
}

echo "=== PL BATTERY mode=$M START $(date -Is) ==="
nvidia-smi --query-gpu=index,power.limit,power.draw,temperature.gpu,clocks.current.graphics,clocks.current.memory --format=csv,noheader
run_probe "pl${M}-warmup" fill_8k.txt
run_probe "pl${M}-8k-r1"  fill_8k.txt
run_probe "pl${M}-8k-r2"  fill_8k.txt
run_probe "pl${M}-32k-r1" fill_32k.txt
run_probe "pl${M}-32k-r2" fill_32k.txt
run_probe "pl${M}-64k-r1" fill_64k.txt
run_probe "pl${M}-128k-r1" fill_128k.txt
run_probe "pl${M}-192k-r1" fill_192k.txt
run_probe "pl${M}-255k-r1" fill_255k.txt
echo "=== PL BATTERY mode=$M END $(date -Is) ==="
nvidia-smi --query-gpu=index,power.limit,power.draw,temperature.gpu,clocks.current.graphics,clocks.current.memory --format=csv,noheader
echo "BATTERY_DONE $M $(date -Is)"