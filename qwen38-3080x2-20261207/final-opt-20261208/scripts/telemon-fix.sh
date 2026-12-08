#!/bin/bash
# Stage12 telemetry v2: float-safe temps, 2s sampling, STOP68 watchdog
D=/root/qe-lab/results/stage12
echo "ts,t1,p1,u1,m1,cg1,cm1,t2,p2,u2,m2,cg2,cm2" > "$D/telemetry.csv"
while true; do
  ts=$(date +%s)
  L0=$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.current.graphics,clocks.current.memory --format=csv,noheader,nounits -i 0 | tr -d ' ')
  L1=$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,clocks.current.graphics,clocks.current.memory --format=csv,noheader,nounits -i 1 | tr -d ' ')
  echo "$ts,$L0,$L1" | tr ' ' ',' >> "$D/telemetry.csv"
  t1=${L0%%,*}
  t2=${L1%%,*}
  awk -v a="$t1" -v b="$t2" 'BEGIN{exit !(a>=68 || b>=68)}' && touch "$D/STOP68"
  sleep 2
done