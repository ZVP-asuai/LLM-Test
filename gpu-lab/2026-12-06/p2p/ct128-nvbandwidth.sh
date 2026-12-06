#!/usr/bin/env bash
# Run inside CT128 with the NVIDIA trial tree mounted read-only.
set -euo pipefail
stage=/mnt/ct128-p2p
cuda=/usr/local/cuda-13.0
smi="$stage/userspace-615/nvidia-smi"
work=$(mktemp -d /root/ct128-nvbandwidth.XXXXXX)
export TMPDIR="$work"
export PATH="$cuda/bin:$PATH"
export LD_LIBRARY_PATH="$stage/trial-lib:$cuda/lib64"
nvml_header=$(find "$stage/nvml-dev" -name nvml.h -print -quit)
test -r "$nvml_header"
export CPATH="$(dirname "$nvml_header")${CPATH:+:$CPATH}"
export LIBRARY_PATH="$stage/trial-lib:$cuda/lib64/stubs"
ids=00000000:01:00.0,00000000:C1:00.0
export CUDA_VISIBLE_DEVICES=$("$smi" -i "$ids" --query-gpu=uuid --format=csv,noheader | paste -sd,)
cmake -S "$stage/nvbandwidth" -B "$work/build" -DCMAKE_CUDA_ARCHITECTURES=86 \
    -DCMAKE_CUDA_COMPILER="$cuda/bin/nvcc" -DFETCHCONTENT_SOURCE_DIR_ARGPARSE="$stage/argparse"
cmake --build "$work/build" -j4
temperatures_ok() {
    "$smi" -i "$ids" --query-gpu=temperature.gpu --format=csv,noheader,nounits |
        awk 'NF != 1 || $1 <= 0 || $1 >= 65 {bad=1} END {exit (NR != 2 || bad)}'
}
temperatures_ok
timeout --kill-after=3 60 "$work/build/nvbandwidth" --bufferSize 256 --testSamples 3 \
    --testcase device_to_device_memcpy_read_ce device_to_device_memcpy_write_ce \
    device_to_device_memcpy_read_sm device_to_device_memcpy_write_sm &
job=$!
while kill -0 "$job" 2>/dev/null; do
    if ! temperatures_ok; then kill -TERM "$job"; wait "$job" || true; exit 75; fi
    sleep 1
done
wait "$job"
"$smi" -i "$ids" --query-gpu=pci.bus_id,temperature.gpu --format=csv
