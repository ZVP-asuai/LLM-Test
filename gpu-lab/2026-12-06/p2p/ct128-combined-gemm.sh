#!/usr/bin/env bash
# Run inside CT128 after the combined GPU Unlock, BAR1, and P2P boot.
set -euo pipefail

stage=/mnt/ct128-p2p
cuda=/usr/local/cuda-13.5
smi="$stage/userspace-615/nvidia-smi"
work=$(mktemp -d /root/ct128-combined-gemm.XXXXXX)
export TMPDIR="$work"
export LD_LIBRARY_PATH="$stage/trial-lib:$cuda/lib64"
"$cuda/bin/nvcc" -O3 -arch=sm_86 "$stage/gpu-gemm-baseline.cu" -lcublas -o "$work/gemm"

for bus in 00000000:01:00.0 00000000:C1:00.0; do
    temp=$("$smi" -i "$bus" --query-gpu=temperature.gpu --format=csv,noheader,nounits)
    awk -v t="$temp" 'BEGIN {exit !(t > 0 && t < 60)}'
    uuid=$("$smi" -i "$bus" --query-gpu=uuid --format=csv,noheader)
    printf '\n%s\n' "$bus"
    timeout --kill-after=3 12 env CUDA_VISIBLE_DEVICES="$uuid" "$work/gemm"
    "$smi" -i "$bus" --query-gpu=temperature.gpu,power.draw --format=csv
done
