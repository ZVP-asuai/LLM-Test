#!/bin/bash
# soak30.sh — 30-мин sustained mixed load (stability control, финальный конфиг)
# циклы: 8K single, 32K single, 8K par2, 128K single, 64K single (~75s/цикл, ~120 запросов за 30 мин)
set -u
D=/root/qe-lab/results/stage12
P=/root/qe-lab/prompts/soak
J=$D/soak-probes.jsonl
mkdir -p "$P"
END=$(( $(date +%s) + 1800 ))
i=0
echo "SOAK_START $(date -Is)"
while [ "$(date +%s)" -lt "$END" ]; do
  [ -f "$D/STOP68" ] && { echo "ABORT STOP68"; exit 9; }
  i=$((i+1))
  m=$(( i % 5 ))
  case $m in
    1) src=fill_8k.txt;   tag="soak-$i-8k";   kind=single ;;
    2) src=fill_32k.txt;  tag="soak-$i-32k";  kind=single ;;
    3) src=fill_8k.txt;   tag="soak-$i-8kp";  kind=par2 ;;
    4) src=fill_128k.txt; tag="soak-$i-128k"; kind=single ;;
    0) src=fill_64k.txt;  tag="soak-$i-64k";  kind=single ;;
  esac
  f="$P/$tag.txt"
  { echo "[nonce $tag $(date +%s%N)]"; cat "/root/qe-lab/prompts/$src"; } > "$f"
  if [ "$kind" = "par2" ]; then
    python3 /root/qe-lab/final-probe.py par2 "$tag" "$f" 256 "$J" >> "$D/soak.log" 2>&1
  else
    python3 /root/qe-lab/final-probe.py single "$tag" "$f" 256 "$J" >> "$D/soak.log" 2>&1
  fi
  rc=$?
  echo "$(date -Is) iter=$i $kind $tag rc=$rc" >> "$D/soak.log"
  [ $rc -ne 0 ] && { echo "SOAK ABORT rc=$rc at iter $i"; exit 1; }
done
echo "SOAK_DONE iters=$i $(date -Is)"