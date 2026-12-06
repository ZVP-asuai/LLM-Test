#!/usr/bin/env bash
# Run inside CT128 with the prepared NVIDIA 615.71.09 tree mounted read-only.
set -euo pipefail

stage=/mnt/ct128-p2p
cuda=/usr/local/cuda-13.0
work=$(mktemp -d /root/ct128-p2p.XXXXXX)
export TMPDIR="$work"
export LD_LIBRARY_PATH="$stage/trial-lib:$cuda/lib64"
export PATH="$cuda/bin:$PATH"
smi="$stage/userspace-615/nvidia-smi"
cards=(00000000:01:00.0 00000000:C1:00.0)
uuid_a=$("$smi" -i "${cards[0]}" --query-gpu=uuid --format=csv,noheader)
uuid_b=$("$smi" -i "${cards[1]}" --query-gpu=uuid --format=csv,noheader)
export CUDA_VISIBLE_DEVICES="$uuid_a,$uuid_b"
printf 'Work directory: %s\n' "$work"
"$smi" --query-gpu=pci.bus_id,name,driver_version --format=csv

check_temp() {
    local card temp
    for card in "${cards[@]}"; do
        temp=$("$smi" -i "$card" --query-gpu=temperature.gpu --format=csv,noheader,nounits) || return
        awk -v t="$temp" 'BEGIN {exit !(t > 0 && t < 65)}' || return
    done
}

run_bounded() {
    local seconds=$1 pid
    shift
    check_temp || { echo 'GPU temperature unavailable or at least 65 C' >&2; return 75; }
    printf '\n== %s ==\n' "$*"
    timeout --kill-after=3 "$seconds" "$@" &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
        if ! check_temp; then
            kill -TERM "$pid" 2>/dev/null || true
            wait "$pid" || true
            echo 'GPU temperature limit reached' >&2
            return 75
        fi
        sleep 1
    done
    wait "$pid"
}

nvcc -O2 -std=c++17 -arch=sm_86 -o "$work/p2p-integrity" \
    "$stage/contrib/integrity/p2p-integrity.cu" -ldl
nvcc -O2 -arch=sm_86 -I "$stage/cuda-samples/Common" -o "$work/simpleP2P" \
    "$stage/cuda-samples/Samples/0_Introduction/simpleP2P/simpleP2P.cu"
nvcc -O2 -arch=sm_86 -I "$stage/cuda-samples/Common" -o "$work/p2pBandwidthLatencyTest" \
    "$stage/cuda-samples/Samples/5_Domain_Specific/p2pBandwidthLatencyTest/p2pBandwidthLatencyTest.cu"

run_bounded 15 "$work/p2p-integrity" --selftest --max-mib 256
run_bounded 90 "$work/p2p-integrity" --pair 0000:01:00.0 0000:c1:00.0 \
    --max-mib 256 --repeat 1 --timeout 80 --op-timeout 12
run_bounded 35 "$work/simpleP2P"
run_bounded 45 "$work/p2pBandwidthLatencyTest"
"$smi" -i "${cards[0]},${cards[1]}" --query-gpu=pci.bus_id,temperature.gpu,power.draw --format=csv
