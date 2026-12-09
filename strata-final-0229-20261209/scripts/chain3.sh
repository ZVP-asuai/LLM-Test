#!/bin/bash
# chain3.sh — завершающая часть цепочки CT128 после серий MTP/DFlash2/PREV (повторный запуск после исправления распознавания
# загруженного слоя MTP в final-decide.py): выбор механизма по правилу задания, постоянный финальный юнит (старт с загрузкой,
# 256K, 15 минут последовательных запросов, остановка с замером), конечное состояние. Страховка на момент исчерпания лимита
# лабораторных работ та же, что в chain2.sh.
F=/var/lib/strata-data/final-20261209; T=$F/tests
DL=$(( $(cat $F/LAB_CLOCK_START) + 3600 ))
log(){ echo "CHAIN $(date +%T) $*"; }
( while [ "$(date +%s)" -lt "$DL" ]; do sleep 3; done
  if [ ! -f $T/stage3.done ]; then log "DEADLINE: experiments stopped at the time limit"
    systemctl stop strata-final-lab strata-final 2>/dev/null
    bash /root/strata-research-20261208/c5-arm-restore.sh config-run-pin.json > $T/deadline-restore.log 2>&1
    log "DEADLINE: previous prod restored, active=$(systemctl is-active strata-restored)"
  fi ) &
echo $! > $T/.deadline.pid
log "start, lab time limit at $(date -d @$DL +%T)"
python3 $F/bin/final-decide.py > $T/decide.out 2>&1
log "decide rc=$? $(python3 -c "import json;d=json.load(open('$T/decision.json'));print(d['winner'],'|',d['why'])" 2>&1 | cut -c1-300)"
bash $F/bin/f-unit.sh $F/config-final.json 120 > $T/f-unit.out 2>&1
log "unit written rc=$? $(grep -c 'TimeoutStopSec=120' /etc/systemd/system/strata-final.service 2>/dev/null) tstop-lines"
bash $F/bin/stage3.sh 15 > $T/stage3.log 2>&1
log "stage3 rc=$? $(grep -E '^(NEEDLE|START|STOP)' $T/stage3.log | cut -c1-260 | tr '\n' ';')"
python3 $F/bin/final-endstate.py > $T/endstate.out 2>&1
log "endstate rc=$? $(tail -n 2 $T/endstate.out | tr '\n' ' ' | cut -c1-300)"
log "END"
