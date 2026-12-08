#!/bin/bash
# pl-ladder.sh — PL-лестница 280->200 Вт, непрерывная нагрузка, без cooldown-пауз (MASTER TASK 20261208 §6).
# Запуск владельцем из root@AI:~#:
#   bash /mnt/models-rw/pl-ladder-20261208.sh
# или (гарантированная копия из CT128):
#   pct exec 128 -- cat /root/qe-lab/pl-ladder.sh > /root/pl-ladder.sh && bash /root/pl-ladder.sh
# Журнал: CT128:/root/qe-lab/results/pl-ladder-20261208/host-log.txt + консоль.
# Требуется запущенный сервер в CT128 (финальный конфиг, --vision 1); сервер НЕ перезапускается.
# Температурная политика (§4): >=68C — уровень прерывается рано, лестница продолжается на меньшем PL;
# >=70C — жёсткая остановка. Аппаратные защиты не отключаются.
set -u
GPU0=GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2
GPU1=GPU-b7699725-1a85-e056-dfc3-74c6495187b6
LEVELS="280 270 260 250 240 230 220 210 200"
RD=/root/qe-lab/results/pl-ladder-20261208
HL=$RD/host-log.txt

hlog() {
  local msg="$(date -Is) $1"
  echo "$msg"
  pct exec 128 -- bash -c "printf '%s\n' \"$msg\" >> $HL" 2>/dev/null
}

# --- preflight ---
pct exec 128 -- mkdir -p "$RD" 2>/dev/null
if ! pct exec 128 -- curl -s -m 5 http://127.0.0.1:8080/v1/models 2>/dev/null | grep -q qwen3.8; then
  hlog "ABORT server-not-ready-in-CT128"
  exit 1
fi
if pct exec 128 -- test -f "$RD/STOP70"; then
  hlog "ABORT stale-STOP70 remove-it-and-rerun"
  exit 1
fi
pct exec 128 -- bash /root/qe-lab/telemon2-start.sh > /dev/null 2>&1
MIN0=$(nvidia-smi --query-gpu=power.min_limit --format=csv,noheader,nounits -i "$GPU0" | cut -d. -f1)
MIN1=$(nvidia-smi --query-gpu=power.min_limit --format=csv,noheader,nounits -i "$GPU1" | cut -d. -f1)
hlog "LADDER_START min0=${MIN0}W min1=${MIN1}W levels=$LEVELS"

# --- прогревочный проб (гасит cold-engine артефакт первого пробa) ---
pct exec 128 -- bash /root/qe-lab/pl-warmup.sh > /dev/null 2>&1
WRC=$?
hlog "WARMUP_DONE rc=$WRC"

for L in $LEVELS; do
  if [ "$L" -lt "$MIN0" ] || [ "$L" -lt "$MIN1" ]; then
    hlog "SKIP ${L}W below-min-limit"
    continue
  fi
  pct exec 128 -- rm -f "$RD/STOP68"
  nvidia-smi -i "$GPU0" -pl "$L" > /dev/null 2>&1 || { hlog "ABORT pl-set-fail-gpu0 $L"; exit 2; }
  nvidia-smi -i "$GPU1" -pl "$L" > /dev/null 2>&1 || { hlog "ABORT pl-set-fail-gpu1 $L"; exit 2; }
  RB0=$(nvidia-smi --query-gpu=power.limit --format=csv,noheader,nounits -i "$GPU0" | cut -d. -f1)
  RB1=$(nvidia-smi --query-gpu=power.limit --format=csv,noheader,nounits -i "$GPU1" | cut -d. -f1)
  hlog "PL_SET ${L}W rb0=${RB0} rb1=${RB1}"
  if [ "$RB0" != "$L" ] || [ "$RB1" != "$L" ]; then
    hlog "ABORT readback-mismatch $L"
    exit 2
  fi
  pct exec 128 -- bash /root/qe-lab/pl-phase.sh "$L"
  rc=$?
  T=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits -i "$GPU0,$GPU1" | tr -d '. ' | sort -rn | head -1)
  if [ "$rc" -eq 0 ]; then
    hlog "LEVEL_DONE ${L}W t=${T}"
  elif [ "$rc" -eq 3 ]; then
    hlog "LEVEL_INCOMPLETE68 ${L}W t=${T} continuing-at-lower-PL (policy-4)"
  elif [ "$rc" -eq 10 ]; then
    hlog "ABORT hard70 ${L}W t=${T}"
    exit 3
  else
    hlog "ABORT probe-fail ${L}W rc=$rc"
    exit 2
  fi
  if [ "$T" -ge 7000 ]; then
    hlog "ABORT post-phase-hard70 t=${T}"
    exit 3
  fi
done
hlog "LADDER_DONE last_pl=$L"