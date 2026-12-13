#!/usr/bin/env bash
# post7.sh — ТЗ №5: корректность возврата 124K после вытеснения на штатном бюджете 4096 (§6/§9).
# Один сервер CTRL, сценарий s4 (B124 -> C128 -> возврат B124), C5_MAXTOK=4096.
set -uo pipefail
TZ5=/opt/ct128-lab/tz5; LOG=/opt/ct128-lab/logs; S=$TZ5/scripts
B124=/opt/ct128-lab/tz3/docs/prompt-B124.txt; C128=/opt/ct128-lab/tz4/docs/prompt-C128.txt
URL=http://127.0.0.1:8081/v1
waitup() { local i; sleep 5; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }
echo "TZ5_POST7_START $(date -Iseconds)"
bash $S/start5.sh > $LOG/tz5-post7-start.log 2>&1
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "TZ5_POST7 START_FAIL w$W"; pkill -f 'llama-serve[r]' 2>/dev/null; echo TZ5_POST7_DONE; exit 0; fi
nohup bash $S/mon5.sh "$(cat $LOG/tz5-llama.pid)" 2 "$TZ5/thermal.csv" "POST7" >/dev/null 2>&1 < /dev/null &
MOP=$!
C5_MAXTOK=4096 python3 -I $S/cache5.py $URL $TZ5 s4 $B124 B124 $C128 C128 124K-correct4096 >> $TZ5/results-cache.jsonl 2>> $LOG/tz5-c-err.log
kill $MOP 2>/dev/null
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 2
echo TZ5_POST7_DONE
