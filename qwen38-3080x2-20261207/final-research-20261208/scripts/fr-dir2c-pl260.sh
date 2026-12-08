#!/bin/bash
# fr-dir2c-pl260.sh — Этап C направления №2 (контролируемый перезапуск ТЕСТОВОГО сервера QEngine
# внутри CT128, повтор baseline 8K) + направление №1 (свежие ячейки 260 Вт, методика pl-phase.sh).
# Ждёт завершения fr-dir2.sh (маркер DIR2_AB_DONE), затем:
#   1) стоп сервера+logtee, ожидание освобождения VRAM;
#   2) перезапуск с ТОЙ ЖЕ командой и тем же env (server-env-pre-restart.txt), ожидание API, logtee;
#   3) Этап C: 5 x 8K (mt=800, ext) — повтор baseline этапа A;
#   4) прогрев 3 x 8K (mt=256, как pl-warmup);
#   5) ячейки 260 Вт (методика pl-phase.sh: те же fill-файлы, mt, ext):
#      8k x2 (mt256), 32k x3 (mt256), 64k-lg x2 (mt800+ext), 128k-lg x2 (mt800+ext),
#      255k-r1 x1 (mt256), 255k-lg x1 (mt800+ext).
# Ценовая политика ТЗ: 68C warn; 69.5C rising -> pause; 70C -> abort. PL НЕ меняется (уже 260).
set -u
D=/root/final-research-20261208
P=/root/qe-lab/prompts
J=$D/dir2c-probes.jsonl
LOG=$D/dir2c.log
TELEC=$D/dir2c-telemetry.csv
SERVERLOG=/root/.cache/qengine/logs/qwen3.8-flash-next-qengine.log
QE=/root/models-dl/QEngine-pr56
MODEL="/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1"
mkdir -p "$D" "$D/prompts"
: > "$J"; : > "$LOG"
echo "DIR2C_START $(date -Is)" | tee -a "$LOG"

# --- 0. дождаться этапа A/B ---
w=0
while ! grep -q DIR2_AB_DONE "$D/dir2.log" 2>/dev/null; do
  sleep 15; w=$((w+1))
  [ "$w" -gt 80 ] && { echo "DIR2C_ABORT wait-dir2-timeout $(date -Is)" | tee -a "$LOG"; exit 1; }
done
echo "DIR2_DONE_WAITED ok $(date -Is)" | tee -a "$LOG"

for f in fill_8k.txt fill_32k.txt fill_64k.txt fill_128k.txt fill_255k.txt; do
  [ -f "$P/$f" ] || { echo "DIR2C_ABORT missing $P/$f" | tee -a "$LOG"; exit 1; }
done

INSTR='

ДОПОЛНИТЕЛЬНО: после краткого ответа напиши подробный анализ всего текста выше (не менее 500 слов): основные темы, стиль изложения, повторяющиеся элементы, чем текст начинается и чем заканчивается.'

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
  local t; t=$(tmax); tele
  echo "$(date -Is) guard tmax=$t prev=$PREV" >> "$LOG"
  if [ "$t" -ge 70 ]; then echo "DIR2C_ABORT_T70 t=$t $(date -Is)" | tee -a "$LOG"; exit 10; fi
  if [ "$t" -ge 69.5 ] && [ "$t" -gt "$PREV" ]; then
    echo "DIR2C_PAUSE_69.5_RISING t=$t $(date -Is)" | tee -a "$LOG"
    local w=0
    while [ "$(tmax)" -ge 68 ] && [ "$w" -lt 36 ]; do sleep 20; w=$((w+1)); done
    echo "DIR2C_RESUME t=$(tmax) waited=$((w*20))s $(date -Is)" | tee -a "$LOG"
  fi
  if [ "$t" -ge 68 ]; then echo "DIR2C_WARN68 t=$t $(date -Is)" | tee -a "$LOG"; fi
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
  if [ "$rc" -ne 0 ]; then echo "DIR2C_ABORT_PROBE $tag rc=$rc $(date -Is)" | tee -a "$LOG"; exit 1; fi
}

echo "ts,gpu,temp,power,W,clk,util,vramMiB | ts,mem,MemAvailable_kB,SwapFree_kB" > "$TELEC"

# --- 1. остановка сервера и logtee ---
echo "PRESTOP $(nvidia-smi --query-gpu=memory.used,temperature.gpu,power.limit --format=csv,noheader | tr '\n' ';') $(date -Is)" | tee -a "$LOG"
pkill -f 'server/app[.]py' 2>/dev/null; sleep 8
pkill -f 'logtee[.]py' 2>/dev/null
for i in $(seq 1 24); do
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -rn | head -1)
  [ "${used:-9999}" -lt 100 ] && break; sleep 5
done
echo "SERVER_STOPPED vram_used=${used:-?} $(date -Is)" | tee -a "$LOG"

# --- 2. перезапуск с тем же env/cmd ( фиксируем в server-env-pre-restart.txt ) ---
cd "$QE"
env CUDA_VISIBLE_DEVICES=0,1 FLASH_BOX_REPORT=1 FLASH_KV_BITS=8 FLASH_KV=vram \
    FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 \
    QE_DEVICES=0,1 QE_RUNSH_DEVICES=qe \
    nohup server/run.sh 8080 --model "$MODEL" --max-ctx 262144 --vision 1 \
    > "$D/server-restart-console.log" 2>&1 &
SPID=$!
echo "SERVER_RESTART_PID=$SPID $(date -Is)" | tee -a "$LOG"
ok=0
for i in $(seq 1 120); do
  sleep 5
  if curl -sS --max-time 4 http://127.0.0.1:8080/v1/models 2>/dev/null | grep -q '"data"'; then ok=1; break; fi
done
echo "API_UP=$ok $(date -Is)" | tee -a "$LOG"
[ "$ok" = 1 ] || { echo "DIR2C_ABORT restart-failed" | tee -a "$LOG"; exit 1; }
APID=$(pgrep -f 'server/app[.]py' | head -1)
nohup python3 -I server/logtee.py "$SERVERLOG" 64.0 3 "$APID" > /dev/null 2>&1 &
echo "LOGTEE_PID=$! SERVER_APID=$APID $(date -Is)" | tee -a "$LOG"

# --- 3. Этап C: повтор baseline 5 x 8K (та же методика, что этап A) ---
echo "STAGE_C_START $(date -Is)" | tee -a "$LOG"
for i in 1 2 3 4 5; do probe "C-$i-8k" fill_8k.txt 800 y; done
echo "STAGE_C_END $(date -Is)" | tee -a "$LOG"

# --- 4. прогрев (методика pl-warmup: 3 x 8K mt=256 без ext) ---
for i in 1 2 3; do probe "P260-w$i" fill_8k.txt 256 ""; done

# --- 5. ячейки 260 Вт (методика pl-phase.sh) ---
probe "P260-8k-r4"  fill_8k.txt  256 ""
probe "P260-8k-r5"  fill_8k.txt  256 ""
probe "P260-32k-r3" fill_32k.txt 256 ""
probe "P260-32k-r4" fill_32k.txt 256 ""
probe "P260-32k-r5" fill_32k.txt 256 ""
probe "P260-64k-lg2"  fill_64k.txt  800 y
probe "P260-64k-lg3"  fill_64k.txt  800 y
probe "P260-128k-lg2" fill_128k.txt 800 y
probe "P260-128k-lg3" fill_128k.txt 800 y
probe "P260-255k-r2"  fill_255k.txt 256 ""
probe "P260-255k-lg2" fill_255k.txt 800 y

# --- финальное состояние ---
echo "FINAL_STATE $(nvidia-smi --query-gpu=memory.used,temperature.gpu,power.limit --format=csv,noheader | tr '\n' ';') $(date -Is)" | tee -a "$LOG"
curl -sS --max-time 4 http://127.0.0.1:8080/v1/models 2>/dev/null | head -c 200 >> "$LOG"; echo >> "$LOG"
date -Is > "$D/dir2c.flag"
echo "DIR2C_DONE $(date -Is)" | tee -a "$LOG"