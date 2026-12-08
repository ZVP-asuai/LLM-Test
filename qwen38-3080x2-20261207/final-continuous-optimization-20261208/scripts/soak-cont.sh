#!/bin/bash
# soak-cont.sh [DURATION_S=1800] — непрерывный soak §7: БЕЗ пауз/охлаждения, long-gen 800 токенов,
# все размеры 8K-255K + периодические par2 на 8K. Запускать на оптимальном PL (выбор после ladder-анализа).
# Сервер уже запущен. STOP68 -> rc=9 (нужно снизить PL — действие владельца), STOP70 -> rc=10, probe fail -> rc=1.
set -u
DUR=${1:-1800}
# Уникальный каталог забега (указание владельца 2026-12-08, п.2: предыдущие прогоны НЕ перезаписывать).
# Использование: soak-cont.sh [DURATION_S] [RUN_TAG]; RUN_TAG по умолчанию = timestamp.
# Анализ: python3 /root/qe-lab/soak-cont-analyze.py "$D" "" <путь_к_телеметрии_csv>
TAG=${2:-$(date +%Y%m%d-%H%M%S)}
D=/root/qe-lab/results/soak-cont-$TAG
SD=/root/qe-lab/results/pl-ladder-20261208
P=/root/qe-lab/prompts/soak-cont
J=$D/probes.jsonl
LOG=$D/soak.log
mkdir -p "$P" "$D"
: > "$J"
# Временные границы скана ошибок (п.3): offset серверного лога на старте забега
SERVERLOG=/root/qe-lab/results/stage12/qe-server60.log
{ echo "$SERVERLOG"; wc -l < "$SERVERLOG"; } > "$D/serverlog-offset.txt"

INSTR='

ДОПОЛНИТЕЛЬНО: после краткого ответа напиши подробный анализ всего текста выше (не менее 500 слов): основные темы, стиль изложения, повторяющиеся элементы, чем текст начинается и чем заканчивается.'

START=$(date +%s)
END=$((START + DUR))
echo "SOAKCONT_START dur=$DUR $(date -Is)" | tee "$LOG"

nohup bash -c 'while true; do
  ma=$(awk "/MemAvailable/{print \$2}" /proc/meminfo)
  sf=$(awk "/SwapFree/{print \$2}" /proc/meminfo)
  la=$(cut -d" " -f1-3 /proc/loadavg | tr " " ",")
  echo "$(date +%s),$ma,$sf,$la"
  sleep 10
done' >> "$D/sysmon.log" 2>&1 &
SPID=$!

tsnap() {
  for g in 0 1; do
    nvidia-smi -q -d PERFORMANCE -i "$g" 2>/dev/null | awk -v g="$g" -v ts="$(date +%s)" -v csv="$D/throttle-counters.csv" '
      /SW Power Capping|SW Thermal Slowdown|HW Thermal Slowdown/ && /us$/ {
        name="OTHER"
        if ($0 ~ /HW Thermal/) name="HW_Thermal"
        else if ($0 ~ /SW Thermal/) name="SW_Thermal"
        else name="SW_PowerCap"
        if (match($0, /[0-9]+ us/)) { v=substr($0, RSTART, RLENGTH-3); print ts","g","name","v >> csv }
      }'
  done
}

i=0
tsnap   # начальный снимок счётчиков throttling'а (дельта за soak = факт троттлинга)
W68=0
while [ "$(date +%s)" -lt "$END" ]; do
  [ -f "$SD/STOP70" ] && { echo "ABORT STOP70 $(date -Is)" | tee -a "$LOG"; kill $SPID 2>/dev/null; exit 10; }
  # §4 (MASTER TASK 20261208): 68C = предупреждение (фиксируем и продолжаем; решение о снижении PL — после забегa),
  # 70C = жёсткая остановка. Аппаратные защиты не отключаются.
  if [ -f "$SD/STOP68" ] && [ "$W68" = "0" ]; then
    echo "WARN68 continue-per-§4 $(date -Is)" | tee -a "$LOG"
    W68=1
  fi
  i=$((i+1))
  m=$(( i % 7 ))
  case $m in
    1) tag="sc-$i-8k";   src=fill_8k.txt;   kind=single; mt=800; ext=y ;;
    2) tag="sc-$i-32k";  src=fill_32k.txt;  kind=single; mt=800; ext=y ;;
    3) tag="sc-$i-64k";  src=fill_64k.txt;  kind=single; mt=800; ext=y ;;
    4) tag="sc-$i-8kp";  src=fill_8k.txt;   kind=par2;  mt=256; ext="" ;;
    5) tag="sc-$i-128k"; src=fill_128k.txt; kind=single; mt=800; ext=y ;;
    6) tag="sc-$i-192k"; src=fill_192k.txt; kind=single; mt=800; ext=y ;;
    0) tag="sc-$i-255k"; src=fill_255k.txt; kind=single; mt=800; ext=y ;;
  esac
  f="$P/$tag.txt"
  { echo "[nonce $tag $(date +%s%N)]"; cat "/root/qe-lab/prompts/$src"; [ "$ext" = "y" ] && printf '%s' "$INSTR"; } > "$f"
  if [ "$kind" = "par2" ]; then
    python3 /root/qe-lab/final-probe.py par2 "$tag" "$f" "$mt" "$J" >> "$LOG" 2>&1
  else
    python3 /root/qe-lab/final-probe.py single "$tag" "$f" "$mt" "$J" >> "$LOG" 2>&1
  fi
  rc=$?
  echo "$(date -Is) iter=$i $kind $tag rc=$rc" >> "$LOG"
  if [ $rc -ne 0 ]; then
    echo "SOAKCONT_ABORT rc=$rc iter=$i $(date -Is)" | tee -a "$LOG"
    kill $SPID 2>/dev/null
    exit 1
  fi
done
tsnap
kill $SPID 2>/dev/null
echo "SOAKCONT_DONE iters=$i dur=$(( $(date +%s) - START ))s $(date -Is)" | tee -a "$LOG"
echo "SOAKCONT_RC=0"