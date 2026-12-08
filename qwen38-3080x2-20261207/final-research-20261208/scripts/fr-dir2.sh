#!/bin/bash
# fr-dir2.sh — MASTER TASK 20261208, направление №2: контролируемый опыт деградации 8K-prefill
# после длинных контекстов. Этап A (5x 8K baseline на свежем состоянии сервера),
# этап B (2 последовательности 64K/128K/192K/255K, после каждого длинного — 3 контрольных 8K).
# Этап C (снимок лога KV/sched + перезапуск тестового сервера) — отдельный скрипт fr-dir2c.sh.
# Ценовая политика ТЗ §3: 68C — предупреждение; 69.5C с продолжением роста — пауза (стоп опыта);
# 70C — безусловная остановка. Нонанс в начале каждого промпта (исключение prefix-cache).
# Один активный запрос, фиксированный вывод 800 токенов, та же генерация что в soak-cont (INSTR).
set -u
D=/root/final-research-20261208
P=/root/qe-lab/prompts
J=$D/dir2-probes.jsonl
LOG=$D/dir2.log
TELEC=$D/dir2-telemetry.csv
SERVERLOG=/root/.cache/qengine/logs/qwen3.8-flash-next-qengine.log
mkdir -p "$D" "$D/prompts"
: > "$J"; : > "$LOG"
echo "DIR2_START $(date -Is)" | tee -a "$LOG"

# Та же INSTR-хвостовая инструкция, что в soak-cont.sh (long-gen 800 токенов, finish=length)
INSTR='

ДОПОЛНИТЕЛЬНО: после краткого ответа напиши подробный анализ всего текста выше (не менее 500 слов): основные темы, стиль изложения, повторяющиеся элементы, чем текст начинается и чем заканчивается.'

logoff() { wc -l < "$SERVERLOG" 2>/dev/null || echo 0; }

tele() {
  local ts; ts=$(date +%s)
  for g in 0 1; do
    nvidia-smi --query-gpu=temperature.gpu,power.draw,clocks.sm,utilization.gpu,memory.used --format=csv,noheader,nounits -i "$g" | awk -v ts="$ts" -v g="$g" -F', ' '{print ts",gpu"g",$1","$2","$3","$4","$5}'
  done >> "$TELEC"
  awk -v ts="$ts" '/MemAvailable/{ma=$2} /SwapFree/{sf=$2} END{print ts",mem,"ma","sf}' /proc/meminfo >> "$TELEC"
}

tmax() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -rn | head -1; }

PREV=-1
guard() {
  local t; t=$(tmax)
  tele
  echo "$(date -Is) guard tmax=$t prev=$PREV" >> "$LOG"
  if [ "$t" -ge 70 ]; then echo "DIR2_ABORT_T70 t=$t $(date -Is)" | tee -a "$LOG"; exit 10; fi
  if [ "$t" -ge 69.5 ] && [ "$t" -gt "$PREV" ]; then
    echo "DIR2_PAUSE_69.5_RISING t=$t $(date -Is)" | tee -a "$LOG"
    local w=0
    while [ "$(tmax)" -ge 68 ] && [ "$w" -lt 36 ]; do sleep 20; w=$((w+1)); done
    echo "DIR2_RESUME t=$(tmax) waited=$((w*20))s $(date -Is)" | tee -a "$LOG"
  fi
  if [ "$t" -ge 68 ]; then echo "DIR2_WARN68 t=$t $(date -Is)" | tee -a "$LOG"; fi
  PREV=$t
}

probe() {
  local tag=$1 src=$2
  local f="$D/prompts/$tag.txt"
  { echo "[nonce $tag $(date +%s%N)]"; cat "$P/$src"; printf '%s' "$INSTR"; } > "$f"
  guard
  local off; off=$(logoff)
  python3 /root/qe-lab/final-probe.py single "$tag" "$f" 800 "$J" >> "$LOG" 2>&1
  local rc=$?
  echo "$(date -Is) probe $tag rc=$rc logoff_before=$off logoff_after=$(logoff)" >> "$LOG"
  if [ "$rc" -ne 0 ]; then echo "DIR2_ABORT_PROBE $tag rc=$rc $(date -Is)" | tee -a "$LOG"; exit 1; fi
}

echo "ts,gpu,temp,power,W,clk,util,vramMiB | ts,mem,MemAvailable_kB,SwapFree_kB" > "$TELEC"

# ---- Этап A: baseline, 5 идентичных 8K-запросов (свежее состояние сервера) ----
echo "STAGE_A_START $(date -Is) logoff=$(logoff)" | tee -a "$LOG"
for i in 1 2 3 4 5; do probe "A-$i-8k" fill_8k.txt; done
echo "STAGE_A_END $(date -Is)" | tee -a "$LOG"

# ---- Этап B: 2 последовательности; после каждого длинного контекста — 3 контрольных 8K ----
for seq in 1 2; do
  echo "STAGE_B${seq}_START $(date -Is) logoff=$(logoff)" | tee -a "$LOG"
  for size in 64k 128k 192k 255k; do
    probe "B${seq}-${size}" "fill_${size}.txt"
    for c in 1 2 3; do probe "B${seq}-${size}-c${c}" fill_8k.txt; done
  done
  echo "STAGE_B${seq}_END $(date -Is)" | tee -a "$LOG"
done

# ---- Этап C (часть 1): снимок серверного лога для анализа KV/sched ----
echo "STAGE_B_LOGSNAPSHOT $(date -Is)" | tee -a "$LOG"
tail -n 5000 "$SERVERLOG" > "$D/dir2-serverlog-tail.txt" 2>/dev/null
{ echo "SERVERLOG_FINAL_OFFSET $(logoff)"; wc -l "$SERVERLOG"; } > "$D/dir2-serverlog-final-offset.txt" 2>/dev/null
echo "DIR2_AB_DONE $(date -Is)" | tee -a "$LOG"