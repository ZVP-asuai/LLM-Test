#!/bin/bash
# stage2_chain.sh <файл очереди> <RUN> "<EXTRA>" <запись> ... — GPU LAB, этап 2: ждёт конца очереди сборок
# (BUILD_QUEUE_DONE / BUILD_QUEUE_FAILED в журнале очереди; сборка и измерение не пересекаются), затем stage2_launch.sh.
Q=$1; shift
S=/var/lib/strata-data/ct128-lab-20261204/stage2
say() { echo "$(date +%H:%M:%S) $*"; }
say "waiting for the build queue: $Q"
until grep -q -E 'BUILD_QUEUE_DONE|BUILD_QUEUE_FAILED' "$Q" 2>/dev/null; do sleep 5; done
if grep -q 'BUILD_QUEUE_FAILED' "$Q"; then say "build queue failed - run not started"; exit 3; fi
sleep 5
say "build queue finished: $(grep -c 'BUILD OK' "$Q") engines built"
exec bash "$S/stage2_launch.sh" "$@"
