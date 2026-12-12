#!/usr/bin/env bash
# d4.sh <NCMOE> [MIB] — ТЗ №4 Этап D (только при наличии времени): по одному параметру на NS64.
# Потоки CPU 8/16 (влияют на CPU-вычисление перенесённых экспертов), батчи b4096/ub2048 и b2048/ub1024.
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
Q6K=/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf
NS64=/opt/ct128-lab/tz3/docs/prompt-NS64.txt
NCMOE=${1:?ncmoe}; MIB=${2:-}
tempC() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
waitcool() { for i in $(seq 1 24); do [ "$(tempC)" -le 65 ] && return 0; sleep 10; done; }
waitup() { local i; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }
one() { # one <TAG> [ENV...]
  local TAG=$1; shift
  waitcool
  env LC_MODEL=$Q6K LC_NCMOE=$NCMOE ${MIB:+LC_MOE_MIB=$MIB} "$@" bash $S/start4.sh > "$LOG/tz4-d-$TAG.log" 2>&1
  W=0; waitup || W=$?
  if [ $W -ne 0 ]; then echo "D $TAG START_FAIL w$W"; return 0; fi
  MP=$(cat $LOG/tz4-llama.pid)
  nohup bash $S/mon4.sh "$MP" 2 "$TZ4/thermal.csv" "D-$TAG" >/dev/null 2>&1 < /dev/null & MOP=$!
  OUT=$(TEST="D-$TAG" CFG="q6k-$TAG" RUN=1 PREFIX="d_${TAG}_NS64" MAXTOK=2048 \
        DOCFILE=$NS64 bash $S/bench4.sh http://127.0.0.1:8081/v1 2>&1 | tail -1)
  kill $MOP 2>/dev/null
  echo "D $TAG: $(echo "$OUT" | python3 -I -c 'import json,sys; d=json.loads(sys.stdin.read()); print("decode",d.get("decode_tps"),"wall",d.get("wall_s"),"nonempty",d.get("nonempty"))' 2>/dev/null || echo BAD)"
  pkill -f 'llama-serve[r]' 2>/dev/null; sleep 4
}
one t8     LC_THREADS=8
one t16    LC_THREADS=16
one b4096  LC_B=4096 LC_UB=2048
one ub1024 LC_B=2048 LC_UB=1024
echo D4_DONE
