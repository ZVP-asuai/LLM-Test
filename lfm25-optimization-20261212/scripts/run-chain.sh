#!/usr/bin/env bash
# run-chain.sh — ТЗ№2: последовательное исполнение после матрицы Этапа 2 (GPU один, всё серийно).
# (1) качество llama.cpp на конфигурации ctrl (b2048/ub2048 f16) + gen-лестница 512/1024 на A
# (2) Q4_K_M: A spot + C 128K
# (3) TensorFold Этап 4: cold-start, cache-gib, KV_PAGES=0, диалог
set -uo pipefail
LAB=/opt/ct128-lab; LOG=$LAB/logs
pkill -f 'bin/llama-server' 2>/dev/null; sleep 2

echo "=== BLOCK1 quality-llamacpp $(date +%H:%M:%S) ==="
LC_B=2048 LC_UB=2048 LC_KV=f16 LC_SPEC=none bash $LAB/lab/start-llamacpp.sh f16 > $LOG/start-final.log 2>&1 || { echo B1_START_FAIL; exit 3; }
python3 -I $LAB/lab/make-quality-prompts.py || { echo PROMPTS_FAIL; }
BENCH_CFG=ctrl bash $LAB/lab/quality2.sh llamacpp http://127.0.0.1:8081/v1
BENCH_CFG=ctrl-gen512 BENCH_MAX_TOKENS=512 BENCH_TESTS="A" BENCH_RUN_FILTER=1 bash $LAB/lab/bench.sh llamacpp http://127.0.0.1:8081/v1 1
BENCH_CFG=ctrl-gen1024 BENCH_MAX_TOKENS=1024 BENCH_TESTS="A" BENCH_RUN_FILTER=1 bash $LAB/lab/bench.sh llamacpp http://127.0.0.1:8081/v1 1
pkill -f 'bin/llama-server'; sleep 3

echo "=== BLOCK2 q4km $(date +%H:%M:%S) ==="
bash $LAB/lab/run-q4km.sh

echo "=== BLOCK3 tensorfold $(date +%H:%M:%S) ==="
bash $LAB/lab/run-tf2.sh
echo CHAIN_DONE
