#!/usr/bin/env bash
# rerun-quality.sh — повтор блока качества (в первом прогоне quality2.sh получал текстовый файл
# вместо JSON-тела — исправлено; Q128-документ перегенерирован под бюджет >=4096 на генерацию).
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs
pkill -f 'bin/llama-server' 2>/dev/null; sleep 2
[ -f "$LOG/quality2.jsonl" ] && mv "$LOG/quality2.jsonl" "$LOG/quality2-run1-bad.jsonl"
LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=none bash $LAB/lab/start-llamacpp.sh f16 > $LOG/start-final.log 2>&1 || { echo START_FAIL; exit 3; }
python3 -I $LAB/lab/make-quality-prompts.py || { echo PROMPTS_FAIL; }
BENCH_CFG=ctrl bash $LAB/lab/quality2.sh llamacpp http://127.0.0.1:8081/v1
pkill -f 'bin/llama-server'
echo QUALITY2_RERUN_DONE
