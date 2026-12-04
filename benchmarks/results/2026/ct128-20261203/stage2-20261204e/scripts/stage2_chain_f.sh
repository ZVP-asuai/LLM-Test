#!/bin/bash
# stage2_chain_f.sh <pid-пакета-e> — GPU LAB, этап 2: ждёт конца пакета e (stage2-20261204e) и запускает пакет f —
# разбор окна 64K: одиночные патчи в 64K (3 повтора) и повторы S3 / REF-0 / S2 по 5 повторов (подтверждение и разброс
# контроля в этом окне). Ничего не запускает при защитном останове пакета e или если его процесс исчез без маркера.
L=/ct128-lab-20261203
S=/var/lib/strata-data/ct128-lab-20261204/stage2
E=$L/logs/stage2-20261204e-batch.log
PID=${1:-}
say() { echo "$(date +%H:%M:%S) $*"; }
say "waiting for batch e (pid ${PID:-?})"
while ! grep -q -E 'STAGE2_BATCH_DONE|STAGE2_GUARD' "$E"; do
  if [ -n "$PID" ] && ! kill -0 "$PID" 2>/dev/null; then
    say "batch e process $PID is gone without a final marker - f not launched"
    exit 3
  fi
  sleep 20
done
if grep -q 'STAGE2_GUARD' "$E" || ! grep -q 'STAGE2_BATCH_DONE' "$E"; then
  say "batch e ended with a guard stop - f not launched"
  exit 4
fi
say "batch e done -> launching stage2-20261205f"
sleep 15                                                             # выход предыдущего движка; записи сами ждут свободные карты
SCRIPT=stage2_run3.sh bash "$S/stage2_launch.sh" stage2-20261205f '--parts=matrix' \
  s2-pr7015:3:64k s2-staging:3:64k s2-equal-tail:3:64k s3-four:5:64k control-repeat:5:64k s2-stock:5:64k
say "chain f finished rc=$?"
