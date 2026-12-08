#!/bin/bash
# Manual A/B probes: wait for restarted Strata (with STRATA_PREFILL_ROUTED_STREAM=1 + STRATA_PF_FUSED=1), then probe
set -u
D=/root/qe-lab/results/final
P=/root/qe-lab/prompts
API=http://127.0.0.1:8080
PROBE=/root/qe-lab/final-probe.py
OUT=$D/strata-ab-probes.jsonl
LOG=$D/ab-manual.log

echo "AB_MANUAL_START $(date -Is)" >> "$LOG"
for w in $(seq 1 90); do
  if curl -s --max-time 3 "$API/v1/models" | grep -q '"data"'; then echo "AB_SERVER_READY $(date -Is)" >> "$LOG"; break; fi
  if grep -q "AB_MANUAL_DONE" "$LOG" 2>/dev/null; then break; fi
  sleep 5
done
run() {
  echo "--- $1 $(date -Is)" >> "$LOG"
  timeout 600 python3 "$PROBE" single "ab2-$1" "$2" "$3" "$OUT" "$API" >> "$LOG" 2>&1
}
run warm "$P/fill_8k.txt" 512
run 8k-r1 "$P/fill_8k.txt" 256
run 8k-r2 "$P/fill_8k.txt" 256
run 32k-r1 "$P/fill_32k.txt" 128
run 32k-r2 "$P/fill_32k.txt" 128
# engine log check: were the vars recognized?
echo "=== ENGINE VAR CHECK ===" >> "$LOG"
export PATH=$HOME/.local/bin:$PATH
timeout 30 strata logs 2>&1 | grep -iE "STRATA_PREFILL_ROUTED_STREAM|STRATA_PF_FUSED|routed|fused|unknown|ignored|unrecognized" | tail -10 >> "$LOG" 2>&1
echo "AB_MANUAL_DONE $(date -Is)" >> "$LOG"