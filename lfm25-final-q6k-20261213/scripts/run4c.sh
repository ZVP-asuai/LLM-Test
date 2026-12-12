#!/usr/bin/env bash
# run4c.sh — ТЗ №4: продолжение C→E→F с КОРРЕКТНЫМ выбором BEST_N.
# Резерв VRAM считается для ПОЛНОГО контекста 131072: KV(131072) ≈ KV(NS64) + 1.85 ГиБ.
# Цель: свободно 1–2 ГиБ при полном окне → free_NS64 = vram_after_gen(NS64) даёт
# free_full ≈ (20480 − vram_after_gen) − 1850 МиБ ∈ [1024, 2048].
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
Q6K=/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf
echo "TZ4_T_STAGE_C_RUN4C $(date -Iseconds) handoff"
BEST_N=$(python3 -I - <<'PYN'
import json, sys
rows = [json.loads(l) for l in open("/opt/ct128-lab/tz4/results-memory.jsonl", encoding="utf-8")
        if json.loads(l).get("status") == "ok"]
KVD = 1850  # МиБ: прирост KV от 65324 до 131072 токенов (f16, гибрид, по факту ТЗ №3)
cand = []
for r in rows:
    free64 = 20480 - r.get("vram_after_gen_mib", 20480)
    r = dict(r); r["free_full"] = free64 - KVD
    cand.append(r)
    print("CAND", r["ncmoe"], "free64=", free64, "free_full=", r["free_full"], file=sys.stderr)
ok = [r for r in cand if 1024 <= r["free_full"] <= 2048]
if ok:
    print(ok[0]["ncmoe"])          # минимальный перенос с резервом в целевой полосе
else:
    above = [r for r in cand if r["free_full"] > 2048]
    if above: print(above[0]["ncmoe"])   # перебор с запасом > 2 ГиБ — берём минимальный N
    elif cand: print(cand[-1]["ncmoe"])  # иначе максимальный перенос из успешных
    else: print(8)
PYN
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
