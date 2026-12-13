#!/usr/bin/env bash
# b5.sh <NAME> [ENV...] — ТЗ №5 этап B: prefill/decode на 32K/64K/124K для варианта батчей (и потоков).
# MAXTOK=256 — prefill-фокус с коротким decode после полного контекста; CACHEPROMPT=0 (холодный prefill).
# Строки → results-speed.jsonl (RESFILE), thermal → thermal.csv (фаза B-<NAME>).
set -uo pipefail
TZ5=/opt/ct128-lab/tz5; LOG=/opt/ct128-lab/logs; S=$TZ5/scripts
TZ3D=/opt/ct128-lab/tz3/docs
URL=http://127.0.0.1:8081/v1
NAME=${1:?name}; shift
docf() { case $1 in
  NS32) echo $TZ3D/prompt-NS32.txt;; NS64) echo $TZ3D/prompt-NS64.txt;;
  B124) echo $TZ3D/prompt-B124.txt;; *) echo "";; esac; }
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
waitup() { local i; sleep 5; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }

waitcool
echo "TZ5_B $NAME START $(date -Iseconds)"
env "$@" bash $S/start5.sh > $LOG/tz5-b-$NAME-start.log 2>&1
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "TZ5_B $NAME START_FAIL w$W"; tail -2 $LOG/tz5-b-$NAME-start.log; pkill -f 'llama-serve[r]' 2>/dev/null; echo "TZ5_B $NAME DONE"; return 0 2>/dev/null || exit 0; fi
curl -s http://127.0.0.1:8081/props | python3 -I -c "import json,sys;d=json.load(sys.stdin);g=d['default_generation_settings'];print('TZ5_B $NAME n_ctx',g['n_ctx'],'n_ctx_slot',g.get('n_ctx_slot'))" 2>/dev/null
nohup bash $S/mon5.sh "$(cat $LOG/tz5-llama.pid)" 2 "$TZ5/thermal.csv" "B-$NAME" >/dev/null 2>&1 < /dev/null &
MOP=$!
for D in NS32 NS64 B124; do
  F=$(docf $D)
  OUT=$(CACHEPROMPT=0 TEST="B-$NAME-$D" CFG="$NAME" RUN=1 PREFIX="b_${NAME}_$D" MAXTOK=256 \
        DOCFILE=$F RESFILE=$TZ5/results-speed.jsonl bash $S/bench5.sh $URL 2>&1 | tail -1)
  echo "TZ5_B $NAME $D: $(echo "$OUT" | python3 -I -c 'import json,sys
try:
 d=json.loads(sys.stdin.read());print("prefill",d.get("prefill_tps"),"decode",d.get("decode_tps"),"ttft_c",d.get("first_content_s"),"wall",d.get("wall_s"),"nonempty",d.get("nonempty"))
except Exception: print("BAD_ROW")' 2>/dev/null || echo BAD)"
done
echo "TZ5_B $NAME VRAM_MB $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)"
kill $MOP 2>/dev/null
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 3
echo "TZ5_B $NAME DONE $(date -Iseconds)"
