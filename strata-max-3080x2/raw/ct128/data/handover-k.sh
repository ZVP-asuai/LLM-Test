#!/bin/bash
# handover-k.sh — после R5-MTP2_DONE снять R5 (AUXPRE не запускается), запустить R6: длинный контекст AUX vs AUXW16.
D=/root/strata-research-20261208
log() { echo "$(date +%T) $*" >> $D/handover.log; }
cd $D
log "K_WAIT R5-MTP2_DONE"
until grep -q "=== R5-MTP2_DONE" chain-R5.console 2>/dev/null; do
  sleep 2
  grep -q "THERMAL_STOP" c2-temp-ext.log 2>/dev/null && { log "K_ABORT_THERMAL"; exit 0; }
  grep -q "=== CHAIN_DONE R5" chain-R5.console 2>/dev/null && { log "K_ABORT_R5_ALREADY_DONE"; exit 0; }
done
for p in $(pgrep -f "handover-cycle2-final.s[h]"); do kill $p 2>/dev/null; done
sleep 1
for p in $(pgrep -f "chain-cycle2c.s[h] R5"); do kill $p 2>/dev/null; done
for p in $(pgrep -f "wd-ext-cycle2b.s[h] R5"); do kill $p 2>/dev/null; done
kill "$(cat $D/.wd-R5 2>/dev/null)" 2>/dev/null
systemctl stop strata-c2; sleep 7
log "K_R6_START AUX AUXW16 (k128)"
nohup setsid bash wd-ext-cycle2b.sh R6 > /dev/null 2>&1 < /dev/null &
K128=1 DEADLINE_TIME=22:36:00 nohup setsid bash chain-cycle2d.sh R6 AUX AUXW16 > chain-R6.console 2>&1 < /dev/null &
