#!/bin/bash
# Soak v2: float-safe guard (68 warn / 70 abort), >=5 мин непрерывной смешанной нагрузки.
API=${1:-http://127.0.0.1:8080}; DUR=${2:-310}
R=/root/strata-phase2-20261208; cd "$R"
( for i in $(seq 1 900); do
    echo "$(date +%s),$(nvidia-smi --query-gpu=temperature.gpu,power.draw,memory.used,utilization.gpu --format=csv,noheader,nounits | tr '\n' ';')" >> soak-telemetry.csv
    sleep 2
  done ) &
SAMP=$!
END=$(( $(date +%s) + DUR )); IT=0; ERR=0; WARN=0; TMAX=0
while [ "$(date +%s)" -lt "$END" ]; do
  T=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -rn | head -1)
  AB=$(awk -v t="$T" 'BEGIN{print (t>=70)?1:0}')
  WN=$(awk -v t="$T" 'BEGIN{print (t>=68)?1:0}')
  MT=$(awk -v t="$T" -v m="$TMAX" 'BEGIN{print (t>m)?t:m}')
  TMAX=$MT
  [ "$AB" = 1 ] && { echo "SOAK_ABORT temp=$T"; break; }
  [ "$WN" = 1 ] && { WARN=$((WARN+1)); echo "SOAK_WARN68 temp=$T count=$WARN"; }
  TS=$(date +%s%N); IT=$((IT+1))
  if [ $((IT % 2)) -eq 1 ]; then P=/tmp/soak_p8.txt; { echo "soak-$TS-a"; cat /root/qe-lab/prompts/fill_8k.txt; } > $P; else P=/tmp/soak_p32.txt; { echo "soak-$TS-b"; cat /root/qe-lab/prompts/fill_32k.txt; } > $P; fi
  python3 /root/qe-lab/final-probe.py single "soak$IT" "$P" 256 soak-probes.jsonl "$API" qwen3.8 >> soak-run.log 2>&1 || { ERR=$((ERR+1)); echo "PROBE_ERR $IT"; }
done
kill $SAMP 2>/dev/null
echo "SOAK_DONE iters=$IT errors=$ERR warn68=$WARN tmax=$TMAX"; date -Is
awk -F"[;,]" '{if($2>t)t=$2; if($7>t2)t2=$7; if($3>p)p=$3; if($8>p2)p2=$8; n++} END{printf "rows=%d maxT0=%sC maxT1=%sC maxW0=%sW maxW1=%sW\n", n, t, t2, p, p2}' soak-telemetry.csv
grep -c "" soak-probes.jsonl 2>/dev/null
