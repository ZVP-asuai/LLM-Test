#!/usr/bin/env bash
# post6.sh — ТЗ №5 добивка после run5 (в лимите 30 мин):
# 1) CTRL: воспроизводимость базовой конфигурации (§3) — NS32/NS64/B124, MAXTOK=256, cold;
# 2) корректность кэширования на бюджете 2048: s4 124K-pair (вытеснение+возврат+cross-check);
# 3) качество финального кандидата B2 (b4096/ub4096 + дефолты кэша) — 8 типов заданий §9.
set -uo pipefail
TZ5=/opt/ct128-lab/tz5; LOG=/opt/ct128-lab/logs; S=$TZ5/scripts
TZ3D=/opt/ct128-lab/tz3/docs; TZ4D=/opt/ct128-lab/tz4/docs
NS32=$TZ3D/prompt-NS32.txt; NS64=$TZ3D/prompt-NS64.txt; B124=$TZ3D/prompt-B124.txt
B32=$TZ3D/prompt-B32.txt; C128=$TZ4D/prompt-C128.txt
URL=http://127.0.0.1:8081/v1
waitup() { local i; sleep 5; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }

echo "TZ5_POST_START $(date -Iseconds)"
bash $S/start5.sh > $LOG/tz5-post-start.log 2>&1
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "TZ5_POST START_FAIL w$W"; pkill -f 'llama-serve[r]' 2>/dev/null; echo TZ5_POST_DONE; exit 0; fi
nohup bash $S/mon5.sh "$(cat $LOG/tz5-llama.pid)" 2 "$TZ5/thermal.csv" "POST-CTRL" >/dev/null 2>&1 < /dev/null &
MOP=$!

for D in NS32 NS64 B124; do
  OUT=$(CACHEPROMPT=0 TEST="B-CTRL-$D" CFG="CTRL" RUN=1 PREFIX="b_CTRL_$D" MAXTOK=256 \
        DOCFILE=$TZ3D/prompt-$D.txt RESFILE=$TZ5/results-speed.jsonl bash $S/bench5.sh $URL 2>&1 | tail -1)
  echo "TZ5_POST CTRL $D: $(echo "$OUT" | python3 -I -c 'import json,sys
try:
 d=json.loads(sys.stdin.read());print("prefill",d.get("prefill_tps"),"decode",d.get("decode_tps"),"wall",d.get("wall_s"),"nonempty",d.get("nonempty"))
except Exception: print("BAD_ROW")' 2>/dev/null || echo BAD)"
done

export C5_MAXTOK=2048
python3 -I $S/cache5.py $URL $TZ5 s4 $B124 B124 $C128 C128 124K-correct >> $TZ5/results-cache.jsonl 2>> $LOG/tz5-c-err.log
kill $MOP 2>/dev/null
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 3

echo "TZ5_POST_F_B2 $(date -Iseconds)"
F5_CFG=b2 LC_B=4096 LC_UB=4096 bash $S/f5.sh > $LOG/tz5-post-f5.log 2>&1
tail -14 $LOG/tz5-post-f5.log
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 2
echo TZ5_POST_DONE
