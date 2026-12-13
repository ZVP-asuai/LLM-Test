#!/usr/bin/env bash
# cache5.sh — ТЗ №5 этап C (основной приоритет): сценарии кэширования на 4 вариантах сервера.
# defaults (cram 8192, ctxcp 32, cms 8192, idle on) → minstep2048 → cram16384 → off.
# Строки сценариев → results-cache.jsonl; параметры памяти → thermal.csv (mon5) + RAM в журнал.
set -uo pipefail
TZ5=/opt/ct128-lab/tz5; LOG=/opt/ct128-lab/logs; S=$TZ5/scripts
TZ3D=/opt/ct128-lab/tz3/docs; TZ4D=/opt/ct128-lab/tz4/docs
NS32=$TZ3D/prompt-NS32.txt; NS64=$TZ3D/prompt-NS64.txt; B32=$TZ3D/prompt-B32.txt; B124=$TZ3D/prompt-B124.txt; C128=$TZ4D/prompt-C128.txt
URL=http://127.0.0.1:8081/v1; RES=$TZ5/results-cache.jsonl
waitup() { local i; sleep 5; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }

sc_def() {
  python3 -I $S/cache5.py $URL $TZ5 s1 $NS32 NS32 32K
  python3 -I $S/cache5.py $URL $TZ5 s1 $NS64 NS64 64K
  python3 -I $S/cache5.py $URL $TZ5 s1 $B124 B124 124K
  python3 -I $S/cache5.py $URL $TZ5 s2 $NS64 NS64 64K
  python3 -I $S/cache5.py $URL $TZ5 s3 $NS32 NS32 32K
  python3 -I $S/cache5.py $URL $TZ5 s3 $B124 B124 124K
  python3 -I $S/cache5.py $URL $TZ5 s4 $NS32 NS32 $B32 B32 32K-pair
  python3 -I $S/cache5.py $URL $TZ5 s4 $B124 B124 $C128 C128 124K-pair
}
sc_edit() {
  python3 -I $S/cache5.py $URL $TZ5 s3 $NS32 NS32 32K
  python3 -I $S/cache5.py $URL $TZ5 s3 $B124 B124 124K
}
sc_alt124() { python3 -I $S/cache5.py $URL $TZ5 s4 $B124 B124 $C128 C128 124K-pair; }
sc_small() {
  python3 -I $S/cache5.py $URL $TZ5 s1 $NS32 NS32 32K
  python3 -I $S/cache5.py $URL $TZ5 s4 $NS32 NS32 $B32 B32 32K-pair
}

suite() { # suite <NAME> <SCFUNC> [ENV...]
  local NAME=$1 SCF=$2; shift 2
  echo "TZ5_C_SUITE $NAME $(date -Iseconds)"
  env "$@" bash $S/start5.sh > $LOG/tz5-c-$NAME-start.log 2>&1
  local W=0; waitup || W=$?
  if [ $W -ne 0 ]; then echo "TZ5_C $NAME START_FAIL w$W"; pkill -f 'llama-serve[r]' 2>/dev/null; return 0; fi
  nohup bash $S/mon5.sh "$(cat $LOG/tz5-llama.pid)" 2 "$TZ5/thermal.csv" "C-$NAME" >/dev/null 2>&1 < /dev/null &
  local MOP=$!
  curl -s http://127.0.0.1:8081/slots > "$LOG/tz5-slots-c-$NAME.json" 2>/dev/null
  $SCF >> $RES 2>> $LOG/tz5-c-err.log
  echo "TZ5_C $NAME RAM_USED_MB $(free -m | awk '/Mem:/ {print $3}') SWAP_MB $(free -m | awk '/Swap:/ {print $3}')"
  kill $MOP 2>/dev/null
  pkill -f 'llama-serve[r]' 2>/dev/null; sleep 3
}

suite defaults  sc_def
suite minstep2048 sc_edit   LC_CMS=2048
suite cram16384 sc_alt124   LC_CRAM=16384
suite off      sc_small     LC_CRAM=0 LC_CTXCP=0 LC_IDLE=0
echo TZ5_C_DONE
