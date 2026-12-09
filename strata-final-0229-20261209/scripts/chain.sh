#!/bin/bash
# chain.sh — финальная цепочка CT128 (один запуск, без участия оператора): дождаться серии a (DFlash2 x2), контрольный
# экземпляр прежней сборки (PREV, та же нагрузка), настоящий MTP x2 (третий повтор — если укладывается в лимит лабораторных
# работ), выбор механизма по правилу задания, постоянный финальный юнит (старт с загрузкой, 256K, 15 минут последовательных
# запросов, остановка с замером), конечное состояние. В момент исчерпания лимита все эксперименты останавливаются страховкой
# и возвращается прежний прод, кроме случая, когда финальная проверка уже завершилась сама.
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
for i in $(seq 1 240); do grep -q '^SERIES_END' $T/series-a.log 2>/dev/null && break; sleep 5; done
log "series a finished: $(grep -c '^INSTANCE_END .* ok=True' $T/series-a.log) ok of 2"
run(){ # $1 — план, $2 — метка серии
  python3 $F/bin/final-run.py --plan "$1" --tag "$2" --allow-stop-prod > $T/series-$2.log 2>&1
  log "series $2 plan=$1 rc=$? ok=$(grep -c '^INSTANCE_END .* ok=True' $T/series-$2.log) $(grep -E '^(ABORT|SKIP)' $T/series-$2.log | cut -c1-220)"
}
run PREV p
run MTPR,MTPR b
NOW=$(date +%s)
if [ $((NOW + 245 + 1200 + 30)) -le "$DL" ]; then run MTPR b3; else log "third MTP repetition skipped: lab time limit"; fi
python3 $F/bin/final-decide.py > $T/decide.out 2>&1
log "decide rc=$? $(python3 -c "import json;d=json.load(open('$T/decision.json'));print(d['winner'],'|',d['why'])" 2>&1 | cut -c1-300)"
bash $F/bin/f-unit.sh $F/config-final.json 120 > $T/f-unit.out 2>&1
log "unit written rc=$? $(grep -c 'TimeoutStopSec=120' /etc/systemd/system/strata-final.service 2>/dev/null) tstop-lines"
bash $F/bin/stage3.sh 15 > $T/stage3.log 2>&1
log "stage3 rc=$? $(grep -E '^(NEEDLE|START|STOP)' $T/stage3.log | cut -c1-260 | tr '\n' ';')"
python3 $F/bin/final-endstate.py > $T/endstate.out 2>&1
log "endstate rc=$? $(tail -n 2 $T/endstate.out | tr '\n' ' ' | cut -c1-300)"
log "END"
