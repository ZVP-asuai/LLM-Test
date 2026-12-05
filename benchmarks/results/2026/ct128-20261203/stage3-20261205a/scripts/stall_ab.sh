#!/bin/bash
# stall_ab.sh <запись> [<запись> ...] — GPU LAB, опыт «остановка перед первым токеном = вызов brk против читателя /proc движка».
# запись = [R+]<режим>:<id>:<повторов>:<окна>; префикс R+ — во время записи в CT128 работает читатель (stall_reader.py: читает
# /proc/<pid движка>/smaps_rollup каждые 0,3 с — держит mmap-замок движка на чтение во время обхода); каталог записи - с суффиксом -rd.
# Прогоны - run_golden.py (те же аргументы, что в stage3_run.sh, --parts=matrix), по одной записи за раз. Переменная RUN.
set -u
L=/ct128-lab-20261203
PY=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64/python/bin/python3.12
RUN=${RUN:?RUN}
OUT=$L/runs/$RUN
STOP=$L/stall_reader.stop
RDLOG=$L/logs/$RUN-reader.log
say() { echo "$(date +%H:%M:%S) $*"; }
mkdir -p "$OUT"
cd $L/harness || exit 2
FAILED=0
for e in "$@"; do
  r=0; v=$e
  case "$v" in R+*) r=1; v=${v#R+};; esac
  m=3090
  case "$v" in 3090:*|3080s5:*|pair:*) m=${v%%:*}; v=${v#*:};; esac
  id=${v%%:*}; rest=${v#*:}; reps=${rest%%:*}; cases=${v##*:}
  tag=$m-$id
  [ "$r" = 1 ] && tag=$tag-rd
  [ -s "variants/$id.json" ] || { say "no variant $id"; FAILED=$((FAILED + 1)); continue; }
  LOG=$L/logs/$RUN-$tag.log
  say "START $tag reader=$r reps=$reps cases=$cases"
  if [ "$r" = 1 ]; then
    rm -f "$STOP"
    taskset -c 48 nice -n 19 setsid nohup python3 $L/stall_reader.py "$RDLOG" "$STOP" 0.3 >> "$RDLOG.launch" 2>&1 < /dev/null &
    RP=$!
    sleep 0.5
  fi
  taskset -c 52 $PY -I run_golden.py "variants/$id.json" "$OUT/$tag" "$m" "$L/runs/variants-20261204" "$reps" --cases="$cases" --parts=matrix > "$LOG" 2>&1
  RC=$?
  if [ "$r" = 1 ]; then
    touch "$STOP"
    for i in 1 2 3 4 5 6 7 8 9 10; do kill -0 $RP 2>/dev/null || break; sleep 0.5; done
    kill -0 $RP 2>/dev/null && kill $RP
  fi
  say "END $tag rc=$RC reader=$r valid=$(grep -c '^RESULT .*valid=True' "$LOG") of $(grep -c '^RESULT' "$LOG") batches=$(grep -c '^BATCH' "$LOG")"
  grep -E '^(RESULT|BATCH|COMPLETE|STOP)' "$LOG" | cut -c1-220
  if grep -q '^GUARD_STOP' "$LOG"; then say "STAGE3_GUARD: $tag - batch stopped"; exit 4; fi
  if [ "$RC" -ne 0 ] || grep -q -E '^(SESSION_ERROR|SESSION_INTERRUPTED|ABORT|VARIANT_ERROR|RUN_ERROR|Traceback)' "$LOG"; then
    FAILED=$((FAILED + 1))
    say "STALL_AB_ENTRY_FAILED: $tag"
    grep -E '^(SESSION_ERROR|SESSION_INTERRUPTED|ABORT|VARIANT_ERROR|RUN_ERROR|Traceback|STOP)' "$LOG" | head -n 3 | cut -c1-220
  fi
done
say "STALL_AB_DONE failed=$FAILED of $#"
