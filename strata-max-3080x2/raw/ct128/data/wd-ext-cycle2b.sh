#!/bin/bash
# wd-ext-cycle2b.sh <ROUND> — внешний тепловой предохранитель: max T GPU каждые 2 с -> c2-temp-ext.log.
# >=70 C: снимает цепочку и экземпляр strata-c2 (THERMAL_STOP), причина в логе. Выход после CHAIN_DONE <ROUND> либо в 22:39.
RD=${1:-R9}
D=/root/strata-research-20261208
END=$(date -d "today 22:39:00" +%s)
echo "WD_EXT_START $RD $(date +%T)" >> $D/c2-temp-ext.log
while [ "$(date +%s)" -lt "$END" ]; do
  t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1)
  echo "$(date +%T) EXT $RD $t" >> $D/c2-temp-ext.log
  if [ "$t" -ge 70 ]; then
    echo "THERMAL_STOP $RD $t $(date +%T)" >> $D/c2-temp-ext.log
    pkill -f "chain-cycle2.s[h]"; pkill -f "chain-cycle2b.s[h]"; pkill -f "chain-cycle2c.s[h]"; systemctl stop strata-c2; break
  fi
  grep -q "=== CHAIN_DONE $RD" $D/chain-$RD.console 2>/dev/null && break
  sleep 2
done
echo "WD_EXT_EXIT $RD $(date +%T)" >> $D/c2-temp-ext.log
