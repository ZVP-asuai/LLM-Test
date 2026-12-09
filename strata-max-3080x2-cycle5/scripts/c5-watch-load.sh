#!/bin/bash
# c5-watch-load.sh <ROUND> <deadline HH:MM:SS> <TAG>... — Proxmox HOST, режим чтения (cpu.stat контейнера CT131).
# Когда CT131 нагружен >=90 % три замера подряд (~6 с), запускает в CT128 (pct exec 128) цепочку cycle5 в режиме p.
# Ничего на хосте не меняет. Сам завершается по дедлайну или после запуска.
RD=$1; DEADLINE=$2; shift 2
CG=/sys/fs/cgroup/lxc/131
DEAD=$(date -d "today $DEADLINE" +%s)
cgu() { awk '/^usage_usec/{print $2}' $CG/cpu.stat 2>/dev/null || echo 0; }
echo "WATCH_START $(date +%T) round=$RD deadline=$DEADLINE tags=$*"
busy=0
while [ "$(date +%s)" -lt "$DEAD" ]; do
  c1=$(cgu); sleep 2; c2=$(cgu); pct=$(( (c2 - c1) / 20000 ))
  if [ "$pct" -ge 90 ]; then busy=$((busy + 1)); else busy=0; fi
  echo "$(date +%T) ct131=${pct}% streak=$busy"
  if [ "$busy" -ge 3 ]; then
    echo "LAUNCH $(date +%T) ct131=${pct}%"
    pct exec 128 -- bash -lc "cd /root/strata-research-20261208 && setsid nohup bash chain-cycle5.sh $RD p $* > chain-$RD.console 2>&1 < /dev/null &"
    sleep 8
    pct exec 128 -- head -n 6 /root/strata-research-20261208/chain-$RD.console
    echo "WATCH_FIRED $(date +%T)"; exit 0
  fi
done
echo "WATCH_TIMEOUT $(date +%T)"
