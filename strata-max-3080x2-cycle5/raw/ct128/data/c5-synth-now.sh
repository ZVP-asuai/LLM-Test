# c5-synth-now.sh <TAG> <SECS> — CT128 (stdin): ждёт НОВУЮ прогревочную запись ARM-<TAG>-warm (счётчик >= 2; первая —
# старая, от 07:57), затем 14 с (одна проба без нагрузки), затем синтетическая нагрузка на процессорах соседа SECS секунд.
D=/root/strata-research-20261208; TAG=$1; SECS=${2:-70}; CPUS="0 4 18 19 20 44 46 48"
cnt() { grep -ac "\"tag\": \"ARM-$TAG-warm\"" $D/c5-probes-ARM.jsonl 2>/dev/null || true; }
echo "NOTE BASE 08:13:01-08:14:12 INVALID: stale warm match, instance was loading, no probe overlapped" >> $D/c5-synth.txt
for i in $(seq 1 15); do [ "$(cnt)" -ge 2 ] 2>/dev/null && break; sleep 4; done
sleep 14
T0=$(date +%T)
for c in $CPUS; do timeout "$SECS" taskset -c "$c" sh -c 'while :; do :; done' & done
echo "$TAG start $T0 cpus=$CPUS secs=$SECS warm_records=$(cnt)" >> $D/c5-synth.txt
sleep 4
echo "busy loops running: $(pgrep -fc 'while :; do :; done')"
ps -eo psr,pcpu,args | grep '[w]hile :; do' | cut -c1-60 | head -n 8
sleep $((SECS - 4)); wait
echo "$TAG end $(date +%T)" >> $D/c5-synth.txt
cat $D/c5-synth.txt
