#!/bin/bash
# chain2.sh — CT128-QE-FINAL-v1: opt-матрица (§7) + тёплый диалог + токены + сводка.
# ПУСК после CHAIN1_DONE: setsid nohup bash tools/chain2.sh > logs-chain2.log 2>&1 &
set -u
cd /root/qefinal
echo "CHAIN2_START $(date +%H:%M)"

WMAX=$(python3 - <<'EOF'
import json, glob, os
best = 0
for d in sorted(glob.glob("results-ladder-*K/qf-final")):
    k = int(d.split("-ladder-")[1].split("K/")[0])
    raw = os.path.join(d, "raw.jsonl")
    if not os.path.exists(raw):
        continue
    recs = [json.loads(l) for l in open(raw, encoding="utf-8") if l.strip()]
    if recs and all(r.get("status") == "ok" and r.get("finish_reason") != "length"
                    for r in recs):
        best = max(best, k)
print(best)
EOF
)
echo "WMAX=${WMAX}K"

for ENG in qf-mtp qf-kvfp8; do
  for K in 32 128 $WMAX; do
    python3 -I tools/lc-runner.py --engine "$ENG" --engines engines.json \
      --tasks "tasks-$((K*1024)).json" --prompts "prompts-${K}K" \
      --outdir "results-opt-$ENG-${K}K" > "logs-opt-$ENG-${K}K.log" 2>&1
    echo "OPT_${ENG}_${K}K_EXIT=$? $(grep -oE 'ENGINE_DONE.*' logs-opt-$ENG-${K}K.log | tail -1)"
  done
done

python3 -I tools/qf_warm_probe.py --engine qf-final \
  --prompt "prompts-${WMAX}K/lc01-multi-needle-r0.txt" --out probe-warm.json > logs-warm1.log 2>&1
echo "WARM1_EXIT=$?"
python3 -I tools/qf_warm_probe.py --engine qf-final \
  --prompt "prompts-${WMAX}K/lc01-multi-needle-r1.txt" --out probe-warm-r1.json > logs-warm2.log 2>&1
echo "WARM2_EXIT=$?"

python3 -I tools/qf_tokstats.py results-ladder-*K/qf-final results-opt-*K/* > logs-tokstats.log 2>&1
echo "TOKSTATS_EXIT=$?"
python3 -I tools/qf_summarize.py /root/qefinal > logs-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$?"
echo "CHAIN2_DONE $(date +%H:%M)"
