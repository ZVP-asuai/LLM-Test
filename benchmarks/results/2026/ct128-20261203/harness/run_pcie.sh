#!/usr/bin/env bash
# run_pcie.sh — сопровождение pcie_probe (GPU LAB, этап 2): предусловия, телеметрия, счётчики replay.
# Ничего не меняет в настройках карт. Все три карты должны быть свободны.
#
#   taskset -c 52 bash run_pcie.sh <каталог_результатов> [повторов=21]
set -euo pipefail
export LC_ALL=C
OUT=${1:?каталог результатов}
REPS=${2:-21}
LAB=/ct128-lab-20261203
[ "$(hostname)" = llm-test-128 ] || { echo "unexpected host $(hostname)"; exit 3; }
exec 9>"$LAB/gpu.lock"
flock -n 9 || { echo "gpu busy (lab lock is held)"; exit 4; }
[ -x "$LAB/build/pcie_probe" ] || { echo "missing $LAB/build/pcie_probe"; exit 5; }
[ -e "$OUT" ] && { echo "$OUT already exists"; exit 6; }
APPS=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits | wc -l)
[ "$APPS" = 0 ] || { echo "GPU processes present: $APPS"; exit 7; }
mkdir "$OUT"
nvidia-smi --query-gpu=uuid,pci.bus_id,name,temperature.gpu,memory.used,power.limit,pcie.link.gen.max,pcie.link.width.max,pcie.link.gen.current,pcie.link.width.current \
  --format=csv > "$OUT/nvidia-before.csv"
nvidia-smi -q | awk '/GPU UUID|Replays Since Reset/' > "$OUT/replays-before.txt"
sha256sum "$LAB/build/pcie_probe" "$LAB/harness/pcie_probe.cu" > "$OUT/sha256.txt"
date -Is > "$OUT/started.txt"
taskset -c 50 nvidia-smi dmon -s pucvmet -d 1 -o DT > "$OUT/dmon.txt" 2>&1 &
DMON=$!
( while true; do
    date +%T.%N
    nvidia-smi --query-gpu=pci.bus_id,pcie.link.gen.current,pcie.link.width.current,temperature.gpu,power.draw --format=csv,noheader,nounits
    sleep 0.2
  done ) > "$OUT/link.txt" 2>&1 &
LINK=$!
set +e
taskset -c 48 "$LAB/build/pcie_probe" "$REPS" > "$OUT/pcie_probe.log" 2>&1
RC=$?
set -e
kill "$DMON" "$LINK" 2>/dev/null || true
wait "$DMON" 2>/dev/null || true
wait "$LINK" 2>/dev/null || true
date -Is > "$OUT/finished.txt"
nvidia-smi -q | awk '/GPU UUID|Replays Since Reset/' > "$OUT/replays-after.txt"
nvidia-smi --query-gpu=uuid,temperature.gpu,memory.used --format=csv > "$OUT/nvidia-after.csv"
# RESULT в логе многострочный: оставляем строки от маркера до конца файла и снимаем маркер (только он подходит под s///)
sed -e '/^RESULT /,$!d' -e 's/^RESULT //' "$OUT/pcie_probe.log" > "$OUT/pcie_probe.json"
echo "PROBE_EXIT $RC"
if python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$OUT/pcie_probe.json"; then echo "JSON_OK"; else
  echo "JSON_BAD"; [ "$RC" = 0 ] && RC=8
fi
exit "$RC"
