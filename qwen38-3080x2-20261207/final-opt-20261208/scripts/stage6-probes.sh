#!/bin/bash
# stage6-probes.sh <mode s1|s2|s4> — single 8K/32K x2 + par2 8K/32K при FLASH_MAX_SEQS=<mode>
set -u
M=$1
D=/root/qe-lab/results/stage12
P=/root/qe-lab/prompts/st6-$M
J=$D/st6-$M-probes.jsonl
mkdir -p "$P"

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

nonce() {
  local f="$P/$1.txt"
  { echo "[nonce $1 $(date +%s%N)]"; cat "/root/qe-lab/prompts/$2"; } > "$f"
  echo "$f"
}

echo "=== STAGE6 mode=$M $(date -Is) ==="
nvidia-smi --query-gpu=index,power.limit,temperature.gpu --format=csv,noheader
cooldown
f=$(nonce "st6-$M-warm" fill_8k.txt)
echo "--- warmup"; python3 /root/qe-lab/final-probe.py single "st6-$M-warm" "$f" 256 "$J" 2>&1 | tail -1
for r in 1 2; do
  cooldown
  f=$(nonce "st6-$M-8k-r$r" fill_8k.txt)
  echo "--- 8K r$r"; python3 /root/qe-lab/final-probe.py single "st6-$M-8k-r$r" "$f" 256 "$J" 2>&1 | tail -1
done
for r in 1 2; do
  cooldown
  f=$(nonce "st6-$M-32k-r$r" fill_32k.txt)
  echo "--- 32K r$r"; python3 /root/qe-lab/final-probe.py single "st6-$M-32k-r$r" "$f" 256 "$J" 2>&1 | tail -1
done
cooldown
f=$(nonce "st6-$M-8k-par2" fill_8k.txt)
echo "--- par2 8K"; python3 /root/qe-lab/final-probe.py par2 "st6-$M-8k" "$f" 256 "$J" 2>&1 | tail -1
cooldown
f=$(nonce "st6-$M-32k-par2" fill_32k.txt)
echo "--- par2 32K"; python3 /root/qe-lab/final-probe.py par2 "st6-$M-32k" "$f" 256 "$J" 2>&1 | tail -1
echo "=== STAGE6 mode=$M DONE $(date -Is) ==="