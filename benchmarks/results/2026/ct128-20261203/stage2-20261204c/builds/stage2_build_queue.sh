#!/bin/bash
# stage2_build_queue.sh <дерево> ... - GPU LAB, этап 2: последовательная сборка деревьев (s2-stock, s3-four, одиночные
# патчи) скриптом stage2_build.sh; останавливается на первой неудаче. Журнал - вызывающий перенаправляет в файл.
S=/var/lib/strata-data/ct128-lab-20261204/stage2
say() { echo "$(date +%H:%M:%S) $*"; }
for n in "$@"; do
  say "BUILD_START $n"
  bash "$S/stage2_build.sh" "$n"; rc=$?
  say "BUILD_END $n rc=$rc"
  [ "$rc" -eq 0 ] || { say "BUILD_QUEUE_FAILED $n rc=$rc"; exit "$rc"; }
done
say "BUILD_QUEUE_DONE"
