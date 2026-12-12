#!/usr/bin/env bash
# run4d.sh — ТЗ №4: финальный прогон под остаток бюджета (~35 мин):
# B8 (ncmoe=8) → moe-cache 2048 → качество q4_0/q6k → контекст q6k.
# Сокращения по ТЗ §11 (лимит времени): B0/B4/B6 зафиксированы как OOM (results-memory.jsonl.discarded-waitup),
# размеры кэша 512/1024 не уместились — отмечено в отчёте; параллельная проба только если успеем.
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
Q6K=/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf
echo "TZ4_T_CLOCK_RUN4D $(date -Iseconds)"
echo "TZ4_T_STAGE_B $(date -Iseconds)"
bash $S/place4.sh 2>&1 | tail -4
echo "TZ4_T_STAGE_C $(date -Iseconds)"
bash $S/moecache4.sh 8 > "$LOG/tz4-moe-run.log" 2>&1; tail -3 "$LOG/tz4-moe-run.log"
echo "TZ4_T_STAGE_E $(date -Iseconds)"
bash $S/quality4.sh q4_0 > "$LOG/tz4-q-q4_0-run.log" 2>&1; tail -4 "$LOG/tz4-q-q4_0-run.log"
bash $S/quality4.sh q6k "LC_MODEL=$Q6K" "LC_NCMOE=8" > "$LOG/tz4-q-q6k-run.log" 2>&1; tail -6 "$LOG/tz4-q-q6k-run.log"
echo "TZ4_T_STAGE_F $(date -Iseconds)"
bash $S/ctx4.sh q6k "LC_MODEL=$Q6K" "LC_NCMOE=8" > "$LOG/tz4-ctx-q6k-run.log" 2>&1; tail -3 "$LOG/tz4-ctx-q6k-run.log"
echo "TZ4_T_CLOCK_END $(date -Iseconds)"
pkill -f 'llama-serve[r]' 2>/dev/null
echo TZ4_RUN_DONE
