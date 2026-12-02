#!/usr/bin/env bash
# CANDIDATE ONLY — not yet smoke-tested in CT128 after the connection loss.
# Modes: single=1 DSpine7, dual=2 DSpine7, balanced=4 MTP3, throughput=16 MTP3.
set -euo pipefail
test "$(hostname)" = llm-test-128
D="$(cd "$(dirname "$0")" && pwd)"
R="$D/ninfer/runtime/ninfer-linux-x64-cuda13.4-sm75-80-86-89-120a-7c5553000779"
M="$D/ninfer/Ternary-Bonsai-2.5-27B-PQ2_0-ninfer-v3.ninfer"
export HOME="$D/ninfer/home"
mkdir -p "$HOME"
export CUDA_VISIBLE_DEVICES=0
export LD_LIBRARY_PATH="$R:/opt/nvidia-host:${LD_LIBRARY_PATH:-}"
read -r used temp < <(nvidia-smi --query-gpu=memory.used,temperature.gpu --format=csv,noheader,nounits | head -1 | tr ',' ' ')
awk -v m="$used" -v t="$temp" 'BEGIN{exit !(m<256 && t<70)}' || { echo "GPU not idle or >=70 C"; exit 1; }
case "${1:-balanced}" in
  single) lanes=1; spec=(--spec dspine --draft-model "$D/ninfer/draft/Bonsai-2.5-27B-DSpine-r2-q8-ninfer-v3.ninfer" --draft-tokens 7 --adaptive-mtp);;
  dual) lanes=2; spec=(--spec dspine --draft-model "$D/ninfer/draft/Bonsai-2.5-27B-DSpine-r2-q8-ninfer-v3.ninfer" --draft-tokens 7 --adaptive-mtp);;
  balanced) lanes=4; spec=(--spec mtp --draft-tokens 3);;
  throughput) lanes=16; spec=(--spec mtp --draft-tokens 3);;
  *) echo "Usage: $0 [single|dual|balanced|throughput]"; exit 2;;
esac
"$R/ninfer-serve" "$M" --model-id bonsai2.5-27b --max-context 262144 --kv-capacity 262144 --kv-dtype rk8v4 --gdn-state-fp16 --max-concurrency "$lanes" --prefill-chunk 1024 "${spec[@]}" --ngram-draft-tokens 15 --default-reasoning-effort xhigh --host 127.0.0.1 --port 18830 &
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
