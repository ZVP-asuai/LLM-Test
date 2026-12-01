#!/usr/bin/env bash
set -euo pipefail
test "$(hostname)" = llm-test-128
D="$(cd "$(dirname "$0")" && pwd)"
B="$D/runtime/llama-prism-b12232-f702476/llama-server"
export LD_LIBRARY_PATH="$D/runtime/llama-prism-b12232-f702476:/opt/nvidia-host:${LD_LIBRARY_PATH:-}"
export CUDA_VISIBLE_DEVICES=0
# Exclusive lab GPU: refuse to start beside another GPU workload.
used="$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')"
temp="$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | head -1 | tr -d ' ')"
awk -v m="$used" -v t="$temp" 'BEGIN{exit !(m<256 && t<70)}' || { echo "GPU not idle or >=70 C"; exit 1; }
"$B" -m "$D/model.gguf" --alias bonsai-2.5-27b -ngl 99 -fa on -c 262144 -np 1 -b 2048 -ub 512 -ctk q8_0 -ctv q8_0 --fit off --spec-type draft-mtp --spec-draft-n-min 0 --spec-draft-n-max 2 --spec-draft-p-min 0.1 --reasoning on --reasoning-budget -1 --reasoning-effort xhigh --reasoning-effort-allow xhigh,medium,low --reasoning-effort-fallback xhigh --host 127.0.0.1 --port 18829 --cache-ram 0 &
pid=$!
cleanup(){ kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
while kill -0 "$pid" 2>/dev/null; do
  temp="$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | head -1 | tr -d ' ')"
  if ! awk -v t="$temp" 'BEGIN{exit !(t<70)}'; then echo "GPU >=70 C, stopping"; exit 1; fi
  sleep 0.5
done
wait "$pid"
