#!/bin/bash
# handover-cycle2-final.sh — вся оставшаяся цепочка цикла 2 (без пауз между этапами):
#   после CHAIN_DONE R3: R4 = BASE AUX (детерминированная батарея)
#   после CHAIN_DONE R4: R5 = OFF73 MTP2 (короткая батарея)
#   после CHAIN_DONE R5: adopt-c2.sh (принятие --aux-cpus auto, качество stageQ2, пробы прода)
D=/root/strata-research-20261208
log() { echo "$(date +%T) $*" >> $D/handover.log; }
wait_chain() { until grep -q "=== CHAIN_DONE $1" $D/chain-$1.console 2>/dev/null; do
    sleep 3
    grep -q "THERMAL_STOP" $D/c2-temp-R2.log $D/c2-temp-ext.log 2>/dev/null && return 1
  done; return 0; }
cd $D
log "FINAL_HANDOVER_WAIT"
wait_chain R3 || { log "ABORT_BEFORE_R4"; exit 0; }
log "R4_START BASE AUX (det)"
nohup setsid bash wd-ext-cycle2b.sh R4 > /dev/null 2>&1 < /dev/null &
DET=1 DEADLINE_TIME=22:36:00 nohup setsid bash chain-cycle2c.sh R4 BASE AUX > chain-R4.console 2>&1 < /dev/null &
sleep 5
wait_chain R4 || { log "ABORT_BEFORE_R5"; exit 0; }
log "R5_START PREF MTP2 AUXPRE (mini, det)"
nohup setsid bash wd-ext-cycle2b.sh R5 > /dev/null 2>&1 < /dev/null &
MINI=1 DEADLINE_TIME=22:35:00 nohup setsid bash chain-cycle2c.sh R5 PREF MTP2 AUXPRE > chain-R5.console 2>&1 < /dev/null &
sleep 5
wait_chain R5 || { log "ABORT_BEFORE_ADOPT"; exit 0; }
log "ADOPT_START"
nohup setsid bash adopt-c2.sh > adopt-c2.console 2>&1 < /dev/null &
