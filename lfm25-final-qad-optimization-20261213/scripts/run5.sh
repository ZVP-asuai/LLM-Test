#!/usr/bin/env bash
# run5.sh — ТЗ №5 оркестратор. Порядок: B-CTRL (воспроизводимость базы) → C (приоритет) → B1/B2(/B3)
# → E (parallel 2) → D-потоки (гард по времени) → F (финал по решению §11).
# Активные испытания: от TZ5_T_CLOCK_START до конца F; лимит 30 минут — гарды пропускают необязательное.
set -uo pipefail
TZ5=/opt/ct128-lab/tz5; LOG=/opt/ct128-lab/logs; S=$TZ5/scripts
START=$(date +%s)
echo "TZ5_T_CLOCK_START $(date -Iseconds)"
elapsed_min() { echo $(( ( $(date +%s) - START ) / 60 )); }

echo "TZ5_T_B_CTRL $(date -Iseconds)"
bash $S/b5.sh CTRL

echo "TZ5_T_STAGE_C $(date -Iseconds)"
bash $S/cache5.sh

echo "TZ5_T_B_VARIANTS $(date -Iseconds)"
bash $S/b5.sh B2 LC_B=4096 LC_UB=4096
bash $S/b5.sh B1 LC_B=4096

# B3 — только если B2 дал >=+5% prefill на 124K
B3GO=$(python3 -I - <<'PYB3'
import json
rows = {}
for l in open("/opt/ct128-lab/tz5/results-speed.jsonl", encoding="utf-8"):
    try: r = json.loads(l)
    except Exception: continue
    t = r.get("test") or ""
    if t in ("B-CTRL-B124", "B-B2-B124") and r.get("prefill_tps"):
        rows[t] = r["prefill_tps"]
c, v = rows.get("B-CTRL-B124"), rows.get("B-B2-B124")
print("GO" if (c and v and v >= c * 1.05) else "NO")
PYB3
)
if [ "$B3GO" = "GO" ] && [ "$(elapsed_min)" -lt 18 ]; then
  echo "TZ5_T_B3 $(date -Iseconds) (B2 gain confirmed)"
  bash $S/b5.sh B3 LC_B=8192 LC_UB=4096
else
  echo "TZ5_T_B3 SKIPPED ($B3GO, elapsed $(elapsed_min) min)"
fi

echo "TZ5_T_STAGE_E $(date -Iseconds)"
bash $S/e5.sh

# Этап D — потоки 8/16 (24 = CTRL по умолчанию): лёгкий проб NS64, только при запасе времени
if [ "$(elapsed_min)" -lt 20 ]; then
  echo "TZ5_T_D_THREADS $(date -Iseconds)"
  for TV in 16 8; do
    bash $S/b5.sh T$TV LC_T=$TV
  done
else
  echo "TZ5_T_D_THREADS SKIPPED (elapsed $(elapsed_min) min) — потоки не влияют при offload=0; фиксируем в отчёте"
fi

# Выбор финальной конфигурации: префикс-выигрыш >=5% на >=2 глубинах без деградации decode и VRAM-резерва
read -r FB FU FCFG < <(python3 -I - <<'PYDEC'
import json
rows = []
for l in open("/opt/ct128-lab/tz5/results-speed.jsonl", encoding="utf-8"):
    try: rows.append(json.loads(l))
    except Exception: pass
def get(name, doc, field):
    for r in rows:
        if (r.get("test") or "") == f"B-{name}-{doc}":
            return r.get(field)
    return None
base_pref = {d: get("CTRL", d, "prefill_tps") for d in ("NS32", "NS64", "B124")}
base_dec = {d: get("CTRL", d, "decode_tps") for d in ("NS32", "NS64", "B124")}
best, best_gain = None, 1.0
for name in ("B1", "B2", "B3"):
    gains = []
    ok_dec = True
    for d in ("NS32", "NS64", "B124"):
        p, bp = get(name, d, "prefill_tps"), base_pref.get(d)
        dec, bdec = get(name, d, "decode_tps"), base_dec.get(d)
        if p and bp: gains.append(p / bp - 1.0)
        if dec and bdec and dec < bdec * 0.97: ok_dec = False
    if len(gains) >= 2 and ok_dec and sorted(gains)[0] >= 0.05:
        if sum(gains) / len(gains) > best_gain:
            best, best_gain = name, sum(gains) / len(gains)
if best == "B1": print("4096 2048 b1")
elif best == "B2": print("4096 4096 b2")
elif best == "B3": print("8192 4096 b3")
else: print("2048 2048 ctrl")
PYDEC
)
echo "TZ5_FINAL_DECISION b=$FB ub=$FU cfg=$FCFG (elapsed $(elapsed_min) min)"

echo "TZ5_T_STAGE_F $(date -Iseconds)"
F5_CFG=$FCFG LC_B=$FB LC_UB=$FU bash $S/f5.sh

echo "TZ5_T_CLOCK_END $(date -Iseconds)"
pkill -f 'llama-serve[r]' 2>/dev/null
echo TZ5_RUN_DONE
