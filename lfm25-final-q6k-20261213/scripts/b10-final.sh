#!/usr/bin/env bash
# b10-final.sh — ТЗ №4 добивка: B10 (--n-cpu-moe 10) — резерв VRAM в целевой полосе 1–2 ГиБ,
# плюс этап C на B10: Expert Cache 2048 МиБ, cold + warm (в одном процессе, второй прогон того же NS64).
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LOG=/opt/ct128-lab/logs; S=$TZ4/scripts
Q6K=/opt/ct128-lab/models-q6k/LFM2.5-24B-A2B-Q6_K.gguf
NS64=/opt/ct128-lab/tz3/docs/prompt-NS64.txt
waitup() { local i; sleep 5; for i in $(seq 1 140); do
    curl -sf -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && return 0
    ps aux | grep 'llama-serve[r]' >/dev/null 2>&1 || return 1
    sleep 3; done; return 2; }
snap() { nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1; }
bench() { # bench <PREFIX>
  TEST="B10-$1" CFG="q6k-b10" RUN=1 PREFIX="$1" MAXTOK=2048 DOCFILE=$NS64 \
  bash $S/bench4.sh http://127.0.0.1:8081/v1 2>&1 | tail -1; }

echo "TZ4_B10_PART1_place $(date -Iseconds)"
LC_MODEL=$Q6K LC_NCMOE=10 bash $S/start4.sh > $LOG/tz4-b10-start1.log 2>&1
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "B10 START_FAIL w$W"; pkill -f 'llama-serve[r]' 2>/dev/null; echo B10_DONE; exit 0; fi
curl -s http://127.0.0.1:8081/props | python3 -I -c "import json,sys;d=json.load(sys.stdin);print('B10 n_ctx',d['default_generation_settings']['n_ctx'])"
OUT=$(bench b10_NS64)
VR=$(snap)
python3 -I - "$OUT" "$VR" <<'PY10'
import json, sys
try: d = json.loads(sys.argv[1])
except Exception: d = {}
row = {"variant": "B10+moe0", "ncmoe": 10, "status": "ok", "vram_used_mib": int(sys.argv[2] or 0), "row": d}
open("/opt/ct128-lab/tz4/results-memory.jsonl", "a", encoding="utf-8").write(json.dumps(row, ensure_ascii=False) + "\n")
print("B10_PLACE vram", sys.argv[2], "decode", d.get("decode_tps"), "wall", d.get("wall_s"), "nonempty", d.get("nonempty"))
PY10
pkill -f 'llama-serve[r]'; sleep 4

echo "TZ4_B10_PART2_moe2048 $(date -Iseconds)"
LC_MODEL=$Q6K LC_NCMOE=10 LC_MOE_MIB=2048 bash $S/start4.sh > $LOG/tz4-b10-start2.log 2>&1
W=0; waitup || W=$?
if [ $W -ne 0 ]; then echo "B10_MOE2048 START_FAIL w$W"; tail -3 $LOG/tz4-b10-start2.log; pkill -f 'llama-serve[r]' 2>/dev/null; echo B10_DONE; exit 0; fi
COLD=$(bench b10_moe2048_cold)
echo "B10 moe2048 cold: $COLD"
WARM=$(bench b10_moe2048_warm)
echo "B10 moe2048 warm: $WARM"
python3 -I - "$COLD" "$WARM" <<'PYCW'
import json, sys
def g(s, k):
    try: return json.loads(s).get(k)
    except Exception: return None
c, w = g(sys.argv[1], "wall_s"), g(sys.argv[2], "wall_s")
row = {"mode": "moe-cache-b10", "ncmoe": 10, "mib": 2048, "share": 0,
       "cold": {"wall_s": c, "decode_tps": g(sys.argv[1], "decode_tps")},
       "warm": {"wall_s": w, "decode_tps": g(sys.argv[2], "decode_tps")},
       "delta_pct": (round((c - w) / c * 100, 1) if (c and w) else None)}
open("/opt/ct128-lab/tz4/results-cache.jsonl", "a", encoding="utf-8").write(json.dumps(row, ensure_ascii=False) + "\n")
print("MOE_CACHE_B10 cold", c, "warm", w, "delta%", row["delta_pct"])
PYCW
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 2
echo B10_DONE
