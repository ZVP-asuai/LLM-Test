#!/bin/bash
# qf_tele.sh OUT_CSV — 1 Гц: PCIe rx/tx (dmon -s t), CPU busy %, MemAvailable.
# Остановка по тому же флагу, что telemetry.sh (TELEMETRY_FLAG, файл появился).
out="$1"; flag="${TELEMETRY_FLAG:-/tmp/tele.stop}"
echo "timestamp,pcie_rx_mb_s,pcie_tx_mb_s,cpu_pct,mem_avail_mib" > "$out"
read -r _ u1 n1 s1 i1 w1 pq1 sd1 st1 rest < /proc/stat
while [ ! -f "$flag" ]; do
  dmon=$(nvidia-smi dmon -s t -d 1 -c 1 2>/dev/null | awk '/^[[:space:]]*[0-9]/{print $2","$3; exit}')
  rx=${dmon%%,*}; tx=${dmon##*,}
  [ -z "$rx" ] && rx=N/A && tx=N/A
  read -r _ u2 n2 s2 i2 w2 pq2 sd2 st2 rest < /proc/stat
  busy=$(( (u2+n2+s2+w2+pq2+sd2) - (u1+n1+s1+w1+pq1+sd1) ))
  idle=$(( (i2) - (i1) ))
  tot=$(( busy + idle ))
  if [ "$tot" -gt 0 ]; then cpu=$(awk -v b="$busy" -v t="$tot" 'BEGIN{printf "%.1f", 100*b/t}'); else cpu=N/A; fi
  u1=$u2; n1=$n2; s1=$s2; i1=$i2; w1=$w2; pq1=$pq2; sd1=$sd2
  mem=$(awk '/MemAvailable/{printf "%.0f", $2/1024}' /proc/meminfo)
  echo "$(date '+%Y-%m-%d %H:%M:%S'),$rx,$tx,$cpu,$mem" >> "$out"
done
