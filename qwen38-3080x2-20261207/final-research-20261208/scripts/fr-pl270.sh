#!/bin/bash
# fr-pl270.sh — НАПРАВЛЕНИЕ №1: батарея ячеек 270 Вт (методика pl-phase.sh, те же задания, что 260 Вт).
# ТРЕБУЕТ: владелец заранее выставил PL 270 Вт на Proxmox HOST (команды — в HOST-COMMANDS-RU.md);
# сервер Qwen3.8 в CT128 запущен (порт 8080); сервер НЕ перезапускается, PL НЕ меняется этим скриптом.
# Теги P270-*; результаты в /root/final-research-20261208/pl270-probes.jsonl.
# Ценовая политика ТЗ: 68C warn; 69.5C rising -> pause; 70C -> abort.
set -u
D=/root/final-research-20261208
P=/root/qe-lab/prompts
J=$D/pl270-probes.jsonl
LOG=$D/pl270.log
TELEC=$D/pl270-telemetry.csv
mkdir -p "$D" "$D/prompts"
: > "$J"; : > "$LOG"
echo "PL270_START $(date -Is)" | tee -a "$LOG"

# проверka: PL действительно 270 (readback через nvidia-smi из контейнера работает)
RB=$(nvidia-smi --query-gpu=power.limit --format=csv,noheader,nounits -i 0,1 | tr -d '. ' | sort -u | tr '\n' ',')
echo "PL_READBACK=${RB} $(date -Is)" | tee -a "$LOG"
case "$RB" in 270,*) ;; *) echo "PL270_ABORT readback=$RB expected 270 (владелец: выставьте PL 270 на HOST)"; exit 2;; esac

INSTR='

ДОПОЛНИТЕЛЬНО: после краткого ответа напиши подробный анализ всего текста выше (не менее 500 слов): основные темы, стиль изложения, повторяющиеся элементы, чем текст начинается и чем заканчивается.'

tele() {
  local ts; ts=$(date +%s)
  for g in 0 1; do
    nvidia-smi --query-gpu=temperature.gpu,power.draw,clocks.sm,utilization.gpu,memory.used --format=csv,noheader,nounits -i "$g" | awk -v ts="$ts" -v g="$g" -F', ' '{print ts",gpu"g",$1","$2","$3","$4","$5}'
  done >> "$TELEC"
}
tmax() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -rn | head -1; }
PREV=-1
guard() {
  local t; t=$(tmax); tele
  echo "$(date -Is) guard tmax=$t prev=$PREV" >> "$LOG"
  if [ "$t" -ge 70 ]; then echo "PL270_ABORT_T70 t=$t $(date -Is)" | tee -a "$LOG"; exit 10; fi
  if [ "$t" -ge 69.5 ] && [ "$t" -gt "$PREV" ]; then
    echo "PL270_PAUSE_69.5_RISING t=$t $(date -Is)" | tee -a "$LOG"
    local w=0
    while [ "$(tmax)" -ge 68 ] && [ "$w" -lt 36 ]; do sleep 20; w=$((w+1)); done
    echo "PL270_RESUME t=$(tmax) waited=$((w*20))s $(date -Is)" | tee -a "$LOG"
  fi
  if [ "$t" -ge 68 ]; then echo "PL270_WARN68 t=$t $(date -Is)" | tee -a "$LOG"; fi
  PREV=$t
}
probe() {
  local tag=$1 src=$2 mt=$3 ext=$4
  local f="$D/prompts/$tag.txt"
  { echo "[nonce $tag $(date +%s%N)]"; cat "$P/$src"; [ "$ext" = "y" ] && printf '%s' "$INSTR"; } > "$f"
  guard
  python3 /root/qe-lab/final-probe.py single "$tag" "$f" "$mt" "$J" >> "$LOG" 2>&1
  local rc=$?
  echo "$(date -Is) probe $tag rc=$rc" >> "$LOG"
  if [ "$rc" -ne 0 ]; then echo "PL270_ABORT_PROBE $tag rc=$rc $(date -Is)" | tee -a "$LOG"; exit 1; fi
}
echo "ts,gpu,temp,power,W,clk,util,vramMiB" > "$TELEC"

# 3 прогревочных пробa (ТЗ: после смены PL минимум 3 прогревочных запроса; транзиент не анализируется)
for i in 1 2 3; do probe "P270-w$i" fill_8k.txt 256 ""; done
# ячейки — те же задания, что в лестнице (pl-phase.sh) и в свежем наборе 260 Вт
probe "P270-8k-r1"   fill_8k.txt  256 ""
probe "P270-8k-r2"   fill_8k.txt  256 ""
probe "P270-8k-r3"   fill_8k.txt  256 ""
probe "P270-8k-r4"   fill_8k.txt  256 ""
probe "P270-8k-r5"   fill_8k.txt  256 ""
probe "P270-32k-r1"  fill_32k.txt 256 ""
probe "P270-32k-r2"  fill_32k.txt 256 ""
probe "P270-32k-r3"  fill_32k.txt 256 ""
probe "P270-32k-r4"  fill_32k.txt 256 ""
probe "P270-32k-r5"  fill_32k.txt 256 ""
probe "P270-64k-lg1" fill_64k.txt 800 y
probe "P270-64k-lg2" fill_64k.txt 800 y
probe "P270-64k-lg3" fill_64k.txt 800 y
probe "P270-64k-lg4" fill_64k.txt 800 y
probe "P270-64k-lg5" fill_64k.txt 800 y
probe "P270-128k-lg1" fill_128k.txt 800 y
probe "P270-128k-lg2" fill_128k.txt 800 y
probe "P270-128k-lg3" fill_128k.txt 800 y
probe "P270-128k-lg4" fill_128k.txt 800 y
probe "P270-128k-lg5" fill_128k.txt 800 y
probe "P270-255k-r1" fill_255k.txt 256 ""
probe "P270-255k-r2" fill_255k.txt 256 ""
probe "P270-255k-r3" fill_255k.txt 256 ""
probe "P270-255k-lg1" fill_255k.txt 800 y
probe "P270-255k-lg2" fill_255k.txt 800 y
probe "P270-255k-lg3" fill_255k.txt 800 y

echo "FINAL_STATE $(nvidia-smi --query-gpu=memory.used,temperature.gpu,power.limit --format=csv,noheader | tr '\n' ';') $(date -Is)" | tee -a "$LOG"
date -Is > "$D/pl270.flag"
echo "PL270_DONE $(date -Is)" | tee -a "$LOG"