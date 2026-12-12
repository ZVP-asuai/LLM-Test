#!/usr/bin/env bash
# run4b.sh — ТЗ №4: повтор конвейера B→C→E→F после фикса waitup (503 не считается готовностью)
# и bench4 (argv-срез). Этап A (аудит) и генерация документов выполнены ранее (см. logs/audit4.txt).
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
Q6K=/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf
echo "TZ4_T_CLOCK_FINAL $(date -Iseconds)"

echo "TZ4_T_STAGE_B $(date -Iseconds)"
bash $S/place4.sh 2>&1 | tail -8

echo "TZ4_T_STAGE_B_DECIDE $(date -Iseconds)"
BEST_N=$(python3 -I - <<'PYBEST2'
import json
rows = [json.loads(l) for l in open("/opt/ct128-lab/tz4/results-memory.jsonl", encoding="utf-8") if json.loads(l).get("status") == "ok"]
best = None
for r in rows:
    if 20480 - r.get("vram_after_gen_mib", 20480) >= 1024:
        best = r; break
print(best["ncmoe"] if best else (rows[-1]["ncmoe"] if rows else 8))
PYBEST2
)
echo "TZ4_BEST_N $BEST_N"

echo "TZ4_T_STAGE_C $(date -Iseconds) best_ncmoe=$BEST_N"
bash $S/moecache4.sh "$BEST_N" > "$LOG/tz4-moe-run.log" 2>&1; tail -5 "$LOG/tz4-moe-run.log"
BEST_MIB=$(python3 -I - <<'PYMIB'
import json
best, bw = None, 1e18
for l in open("/opt/ct128-lab/tz4/results-cache.jsonl", encoding="utf-8"):
    r = json.loads(l)
    if r.get("mode") == "moe-cache" and r.get("share") == 0 and isinstance(r.get("cold"), dict):
        w = r["cold"].get("wall_s", 1e18) or 1e18
        if w < bw: bw, best = w, r.get("mib")
print(best if best else "")
PYMIB
)
echo "TZ4_BEST_MIB $BEST_MIB"
if [ -n "$BEST_MIB" ]; then
  SKIP_SIZES=1 bash $S/moecache4.sh "$BEST_N" "$BEST_MIB" > "$LOG/tz4-moe-share-run.log" 2>&1
  tail -5 "$LOG/tz4-moe-share-run.log"
fi

echo "TZ4_T_STAGE_E $(date -Iseconds)"
bash $S/quality4.sh q4_0 > "$LOG/tz4-q-q4_0-run.log" 2>&1; tail -6 "$LOG/tz4-q-q4_0-run.log"
Q6K_ENV=(LC_MODEL=$Q6K LC_NCMOE=$BEST_N)
[ -n "${BEST_MIB:-}" ] && Q6K_ENV+=(LC_MOE_MIB=$BEST_MIB)
bash $S/quality4.sh q6k "${Q6K_ENV[@]}" > "$LOG/tz4-q-q6k-run.log" 2>&1; tail -8 "$LOG/tz4-q-q6k-run.log"

echo "TZ4_T_STAGE_F $(date -Iseconds)"
bash $S/ctx4.sh q4_0 > "$LOG/tz4-ctx-q4_0-run.log" 2>&1; tail -3 "$LOG/tz4-ctx-q4_0-run.log"
bash $S/ctx4.sh q6k "${Q6K_ENV[@]}" > "$LOG/tz4-ctx-q6k-run.log" 2>&1; tail -3 "$LOG/tz4-ctx-q6k-run.log"

echo "TZ4_T_CLOCK_END $(date -Iseconds)"
pkill -f 'llama-serve[r]' 2>/dev/null
echo TZ4_RUN_DONE
