#!/usr/bin/env bash
# start4.sh — ТЗ №4: запуск llama-server (новый скрипт каталога ТЗ №4; скрипты ТЗ №2/№3 не изменяются).
# env: LC_MODEL, LC_NCMOE, LC_MOE_MIB, LC_MOE_SHARE, LC_THREADS, LC_B, LC_UB, LC_CTK, LC_CTV,
#      LC_PARALLEL, LC_FIT (off|on), LC_EXTRA, PORT, LC_ENV (доп. env вида VAR=VAL VAR2=VAL2)
set -uo pipefail
LAB=/opt/ct128-lab; BIN=$LAB/llamacpp/llama-server; LOG=$LAB/logs
pkill -f 'llama-serve[r]' 2>/dev/null || true; sleep 2
MODEL=${LC_MODEL:-/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf}
ARGS=( -m "$MODEL" -ngl 99 -c 131072 -fa on
       -b ${LC_B:-2048} -ub ${LC_UB:-2048}
       -ctk ${LC_CTK:-f16} -ctv ${LC_CTV:-f16}
       --parallel ${LC_PARALLEL:-1}
       --load-mode mlock --fit ${LC_FIT:-off}
       --host 127.0.0.1 --port ${PORT:-8081} )
[ -n "${LC_NCMOE:-}" ]    && ARGS+=( --n-cpu-moe "$LC_NCMOE" )
[ -n "${LC_MOE_MIB:-}" ]  && ARGS+=( --moe-cache-mib "$LC_MOE_MIB" )
[ -n "${LC_MOE_SHARE:-}" ] && ARGS+=( --moe-cache-cpu-share "$LC_MOE_SHARE" )
[ -n "${LC_THREADS:-}" ]  && ARGS+=( -t "$LC_THREADS" )
[ -n "${LC_EXTRA:-}" ]    && ARGS+=( $LC_EXTRA )
printf '%s\n' "${ARGS[*]}" > "$LOG/tz4-last-args.txt"
echo "TZ4_START $(date +%H:%M:%S)"
# LC_ENV применяется к процессу сервера (например LLAMA_MOE_CACHE_IN_GRAPH=0)
if [ -n "${LC_ENV:-}" ]; then
  nohup env $LC_ENV "$BIN" "${ARGS[@]}" > "$LOG/tz4-llama.log" 2>&1 < /dev/null &
else
  nohup "$BIN" "${ARGS[@]}" > "$LOG/tz4-llama.log" 2>&1 < /dev/null &
fi
echo $! > "$LOG/tz4-llama.pid"
echo "TZ4_STARTED pid=$(cat $LOG/tz4-llama.pid)"
