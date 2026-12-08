#!/bin/bash
# wd-ext-cycle2.sh — внешний тепловой предохранитель цикла 2 (предохранитель внутри chain R2 был нерабочий).
# Каждые 2 с: max T GPU -> c2-temp-R2.log. >=70 C: снимает цепочку и экземпляр strata-c2 (THERMAL_STOP), причина в логе.
# Выход: после CHAIN_DONE R3 либо в 22:40.
D=/root/strata-research-20261208
END=$(date -d "today 22:40:00" +%s)
echo "WD_EXT_START $(date +%T)" >> $D/c2-temp-R2.log
while [ "$(date +%s)" -lt "$END" ]; do
  t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1)
  echo "$(date +%T) EXT $t" >> $D/c2-temp-R2.log
  if [ "$t" -ge 70 ]; then
    echo "THERMAL_STOP EXT $t $(date +%T)" >> $D/c2-temp-R2.log
    pkill -f "chain-cycle2.s[h]"; systemctl stop strata-c2; break
  fi
  grep -q "=== CHAIN_DONE R3" $D/chain-R3.console 2>/dev/null && break
  sleep 2
done
echo "WD_EXT_EXIT $(date +%T)" >> $D/c2-temp-R2.log
