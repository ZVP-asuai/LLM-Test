#!/bin/bash
# pl-phase.sh <LEVEL> — набор проб одного уровня Power Limit. Тёплый движок, без cooldown, непрерывно.
# rc: 0=уровень полный, 3=ранний выход при >=68C (PL будет снижен на след. уровне), 10=hard abort >=70C, 1=probe fail
set -u
L=$1
D=/root/qe-lab/results/pl-ladder-20261208
P=/root/qe-lab/prompts/pl-ladder
J=$D/probes.jsonl
LOG=$D/phases.log
mkdir -p "$P"

INSTR='

ДОПОЛНИТЕЛЬНО: после краткого ответа напиши подробный анализ всего текста выше (не менее 500 слов): основные темы, стиль изложения, повторяющиеся элементы, чем текст начинается и чем заканчивается.'

tsnap() {
  # Снимок накопительных счётчиков throttling'а; дельта за уровень = факт троттлинга
  for g in 0 1; do
    nvidia-smi -q -d PERFORMANCE -i "$g" 2>/dev/null | awk -v g="$g" -v ts="$(date +%s)" -v csv="$D/throttle-counters.csv" '
      /SW Power Capping|SW Thermal Slowdown|HW Thermal Slowdown/ && /us$/ {
        name="OTHER"
        if ($0 ~ /HW Thermal/) name="HW_Thermal"
        else if ($0 ~ /SW Thermal/) name="SW_Thermal"
        else name="SW_PowerCap"
        if (match($0, /[0-9]+ us/)) {
          v=substr($0, RSTART, RLENGTH-3)
          print ts","g","name","v >> csv
        }
      }'
  done
}

tguard() {
  [ -f "$D/STOP70" ] && { echo "$(date -Is) STOP70_ABORT"; exit 10; }
  [ -f "$D/STOP68" ] && { echo "$(date -Is) STOP68_EARLY_EXIT level=$L"; exit 3; }
  t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits -i 0,1 | tr -d '. ' | sort -rn | head -1)
  [ "$t" -ge 7000 ] && { echo "$(date -Is) HARD70_ABORT t=$t"; exit 10; }
  [ "$t" -ge 6800 ] && echo "$(date -Is) WARN68 t=$t level=$L" >> "$LOG"
}

run() {
  local tag=$1 src=$2 mt=$3 ext=$4
  local f="$P/$tag.txt"
  { echo "[nonce $tag $(date +%s%N)]"; cat "$src"; [ "$ext" = "y" ] && printf '%s' "$INSTR"; } > "$f"
  python3 /root/qe-lab/final-probe.py single "$tag" "$f" "$mt" "$J" >> "$LOG" 2>&1
  local rc=$?
  echo "$(date -Is) $tag rc=$rc" >> "$LOG"
  [ $rc -ne 0 ] && { echo "PROBE_FAIL $tag rc=$rc"; exit 1; }
}

echo "$(date -Is) PHASE_START level=$L" >> "$LOG"
tsnap
tguard
# 3 прогревочных пробa гасят транзиент живого переключения PL (v1 показал: первый 8K проб после
# PL_SET даёт -38..-46% prefill; не анализируются — теги plW- отфильтрованы анализатором)
run "plW-$L-w1" /root/qe-lab/prompts/fill_8k.txt 256 ""
run "plW-$L-w2" /root/qe-lab/prompts/fill_8k.txt 256 ""
run "plW-$L-w3" /root/qe-lab/prompts/fill_8k.txt 256 ""
tguard
run "pl-$L-8k-r1"  /root/qe-lab/prompts/fill_8k.txt  256 ""
tguard
run "pl-$L-8k-r2"  /root/qe-lab/prompts/fill_8k.txt  256 ""
tguard
run "pl-$L-8k-r3"  /root/qe-lab/prompts/fill_8k.txt  256 ""
tguard
run "pl-$L-32k-r1" /root/qe-lab/prompts/fill_32k.txt 256 ""
tguard
run "pl-$L-32k-r2" /root/qe-lab/prompts/fill_32k.txt 256 ""
tguard
run "pl-$L-64k-lg"  /root/qe-lab/prompts/fill_64k.txt  800 y
tguard
run "pl-$L-128k-lg" /root/qe-lab/prompts/fill_128k.txt 800 y
tguard
run "pl-$L-255k-r1" /root/qe-lab/prompts/fill_255k.txt 256 ""
tguard
run "pl-$L-255k-lg" /root/qe-lab/prompts/fill_255k.txt 800 y
tsnap
echo "$(date -Is) PHASE_DONE level=$L" >> "$LOG"