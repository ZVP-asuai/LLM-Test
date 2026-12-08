#!/bin/bash
# telemon2-start.sh — непрерывная телеметрия 2s (temp/power/util/mem/clocks/fan/PL) + STOP68/STOP70 watchdog
# Запуск: bash /root/qe-lab/telemon2-start.sh  (идемпотентна: один инстанс по pidfile)
set -u
D=/root/qe-lab/results/pl-ladder-20261208
mkdir -p "$D"
PIDF=$D/telemon2.pid
if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then
  echo "ALREADY_RUNNING pid=$(cat "$PIDF")"
  exit 0
fi
CSV=$D/telemetry2.csv
echo "ts,t1,p1,u1,m1,cg1,cm1,f1,pl1,t2,p2,u2,m2,cg2,cm2,f2,pl2" > "$CSV"
nohup bash -c '
D=/root/qe-lab/results/pl-ladder-20261208
CSV=$D/telemetry2.csv
Q="temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.current.graphics,clocks.current.memory,fan.speed,power.limit"
while true; do
  L0=$(nvidia-smi --query-gpu=$Q --format=csv,noheader,nounits -i 0 | tr -d " ")
  L1=$(nvidia-smi --query-gpu=$Q --format=csv,noheader,nounits -i 1 | tr -d " ")
  echo "$(date +%s),$L0,$L1" | tr " " "," >> "$CSV"
  t1=${L0%%,*}
  t2=${L1%%,*}
  awk -v a="$t1" -v b="$t2" "BEGIN{exit !(a>=68 || b>=68)}" && touch "$D/STOP68"
  awk -v a="$t1" -v b="$t2" "BEGIN{exit !(a>=70 || b>=70)}" && touch "$D/STOP70"
  sleep 2
done' > /dev/null 2>&1 &
echo $! > "$PIDF"
echo "TELEMON2_STARTED pid=$(cat "$PIDF") $(date -Is)"