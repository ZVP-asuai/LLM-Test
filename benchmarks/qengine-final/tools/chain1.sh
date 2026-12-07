#!/bin/bash
# chain1.sh — CT128-QE-FINAL-v1: генерация 9 окон -> verify -> ladder.
# ПУСК: setsid nohup bash /root/qefinal/tools/chain1.sh > /root/qefinal/logs-chain1.log 2>&1 &
set -u
cd /root/qefinal
echo "CHAIN1_START $(date +%H:%M)"

pkill -x llama-server 2>/dev/null; sleep 2
nohup /opt/llamacpp-b12977/llama-b12977/llama-server \
  -m /mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf \
  --ctx-size 540672 --port 8081 --host 127.0.0.1 --n-gpu-layers 0 \
  --parallel 1 --fit on --no-webui -t 8 --threads-batch 8 > oracle.log 2>&1 &
ORC=0
for i in $(seq 1 150); do
  ORC=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8081/health)
  [ "$ORC" = "200" ] && break; sleep 2
done
echo "ORACLE=$ORC (CPU, ctx 540672)"
if [ "$ORC" != "200" ]; then echo GEN_CHAIN_ABORT; exit 2; fi

for W in 8192 16384 32768 65536 131072 196608 262144 393216 524288; do
  K=$((W/1024)); D=prompts-${K}K
  if [ -f "$D/gen-meta.json" ]; then echo "SKIP_GEN_${K}K (уже есть)"; continue; fi
  python3 tools/build-tasks.py "$W" "tasks-$W.json"
  T=$(python3 -c "import json;print(json.load(open('tasks-$W.json'))['target_input_tokens_including_chat_template'])")
  QE_CORPUS_TARGET=$T QE_CORPUS_SEEDOFF=$((K*7919)) \
    python3 -I tools/generate-corpus.py --server http://127.0.0.1:8081 \
      --tasks "tasks-$W.json" --out "$D" > "gen-${K}K.log" 2>&1
  echo "GEN_${K}K_EXIT=$? WARN=$(grep -c WARN_EXACT gen-${K}K.log) files=$(ls $D/*.txt 2>/dev/null | wc -l)"
done
pkill -x llama-server 2>/dev/null
echo "GEN_STAGE_DONE $(date +%H:%M)"

# verify: паспорт + A/B high-vs-xhigh (нужны prompts-32K)
python3 -I tools/qf_verify.py --engine qf-final --engines engines.json \
  --prompt prompts-32K/lc01-multi-needle-r0.txt > logs-verify.log 2>&1
echo "VERIFY_EXIT=$? $(tail -c 200 verify.json | head -c 120)"

# ladder: все 9 окон на qf-final, холодный контекст
for W in 8192 16384 32768 65536 131072 196608 262144 393216 524288; do
  K=$((W/1024))
  python3 -I tools/lc-runner.py --engine qf-final --engines engines.json \
    --tasks "tasks-$W.json" --prompts "prompts-${K}K" \
    --outdir "results-ladder-${K}K" > "logs-ladder-${K}K.log" 2>&1
  echo "LADDER_${K}K_EXIT=$? $(grep -oE 'ENGINE_DONE.*' logs-ladder-${K}K.log | tail -1)"
done
echo "CHAIN1_DONE $(date +%H:%M)"
