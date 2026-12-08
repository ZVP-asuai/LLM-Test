#!/bin/bash
# Этап B: матрица контекстов на восстановленной конфигурации (parallel 1, kv int8, :8080).
# Нонусы уникальны для каждой пробы (prompt-cache исключён); телеметрия 2с; CPU-снимок во время 255K.
cd /root/strata-phase2-20261208
FP=/root/qe-lab/final-probe.py; API=http://127.0.0.1:8080
mkdir -p stageB; cd stageB
( for i in $(seq 1 1800); do echo "$(date +%s),$(nvidia-smi --query-gpu=temperature.gpu,power.draw,memory.used,utilization.gpu --format=csv,noheader,nounits | tr '\n' ';')" >> telemetry.csv; sleep 2; done ) &
SAMP=$!
TS=$(date +%s%N)
run() { # run <tag> <ctxfile> <max_tokens>
  local tag=$1 ctx=$2 mt=$3
  local pf="b_$tag.txt"
  { echo "nonceB-$TS-$tag"; cat "$ctx"; } > "$pf"
  echo "=== $tag ==="; date -Is
  python3 "$FP" single "$tag" "$pf" "$mt" probesB.jsonl "$API" qwen3.8 2>&1 | tail -1 | cut -c1-320
}
# прогрев (загрузка ленивая)
run B-warmup /root/qe-lab/prompts/fill_8k.txt 32
# матрица: 8K/32K/64K/128K/192K ×2, 255K ×1 (холод, уникальные нонусы)
run B-8k-r1  /root/qe-lab/prompts/fill_8k.txt  512
run B-8k-r2  /root/qe-lab/prompts/fill_8k.txt  512
run B-32k-r1 /root/qe-lab/prompts/fill_32k.txt 512
run B-32k-r2 /root/qe-lab/prompts/fill_32k.txt 512
run B-64k-r1 /root/qe-lab/prompts/fill_64k.txt 512
run B-64k-r2 /root/qe-lab/prompts/fill_64k.txt 512
run B-128k-r1 /root/qe-lab/prompts/fill_128k.txt 384
run B-128k-r2 /root/qe-lab/prompts/fill_128k.txt 384
run B-192k-r1 /root/qe-lab/prompts/fill_192k.txt 256
run B-192k-r2 /root/qe-lab/prompts/fill_192k.txt 256
run B-255k   /root/qe-lab/prompts/fill_255k.txt 800
# D2: восстановление после длинного контекста — 8K сразу после 255K и через 2 probes
run B-8k-post255k /root/qe-lab/prompts/fill_8k.txt 512
run B-32k-post255k /root/qe-lab/prompts/fill_32k.txt 512
run B-8k-post255k-c3 /root/qe-lab/prompts/fill_8k.txt 512
# тёплый кэш: повтор исходных prompt-файлов (без нонуса) — отдельно от холодной матрицы
echo "=== WARM CACHE CHECKS ==="
python3 "$FP" single B-warm8k  /root/qe-lab/prompts/fill_8k.txt  256 probesB.jsonl "$API" qwen3.8 2>&1 | tail -1 | cut -c1-320
python3 "$FP" single B-warm32k /root/qe-lab/prompts/fill_32k.txt 256 probesB.jsonl "$API" qwen3.8 2>&1 | tail -1 | cut -c1-320
kill $SAMP 2>/dev/null
echo "=== STAGE_B_DONE ==="; date -Is
awk -F"[;,]" '{if($2>t0)t0=$2; if($6>t1)t1=$6; if($3>w0)w0=$3; if($7>w1)w1=$7; if($4>m0)m0=$4; if($8>m1)m1=$8; n++} END{printf "telem rows=%d maxT0=%sC maxT1=%sC maxW0=%sW maxW1=%sW maxMem=%s/%s\n",n,t0,t1,w0,w1,m0,m1}' telemetry.csv
