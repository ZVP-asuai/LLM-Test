# c5-synth.sh <TAG> <SECS> — CT128 (stdin): синтетическая загрузка процессоров соседа CT131 (0,4,18-20,44,46,48 — все внутри
# cpuset CT128) на SECS секунд обычными процессами обычного приоритета (как потоки сервиса CT131). Ничего вне CT128.
# Дожидается загрузки текущего armed-экземпляра (прогревочная проба в c5-probes-ARM.jsonl), ждёт ещё 25 с (одна проба без
# нагрузки), затем запускает нагрузку. Интервал фиксируется в c5-synth.txt.
D=/root/strata-research-20261208; TAG=$1; SECS=${2:-70}; CPUS="0 4 18 19 20 44 46 48"
for i in $(seq 1 70); do grep -aq "\"tag\": \"ARM-$TAG-warm\"" $D/c5-probes-ARM.jsonl 2>/dev/null && break; sleep 4; done
sleep 25
T0=$(date +%T); U0=$(grep -E "^cpu " /proc/stat)
for c in $CPUS; do timeout "$SECS" taskset -c "$c" sh -c 'while :; do :; done' & done
echo "$TAG start $T0 cpus=$CPUS secs=$SECS" >> $D/c5-synth.txt
sleep 5
echo "busy loops running: $(pgrep -fc 'while :; do :; done')"; ps -eo psr,pcpu,args | grep '[w]hile :; do' | cut -c1-60 | head -n 8
sleep $((SECS - 5)); wait
echo "$TAG end $(date +%T)" >> $D/c5-synth.txt
cat $D/c5-synth.txt
python3 - <<'EOF'
import json
for l in open('/root/strata-research-20261208/c5-probes-ARM.jsonl'):
    try:
        s=json.loads(l).get('summary',{})
        if s.get('agg_decode_correct_tok_s') is not None and s.get('tag','').startswith('ARM') and '-08' in s.get('tag',''):
            print(s.get('tag'), s.get('agg_decode_correct_tok_s'), s.get('total_tokens'), s.get('finishes'))
    except Exception as e: pass
EOF
