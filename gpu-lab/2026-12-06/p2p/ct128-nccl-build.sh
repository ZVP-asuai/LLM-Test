#!/usr/bin/env bash
# Run inside CT128 with the prepared NCCL archive mounted read-only.
set -euo pipefail
stage=/mnt/ct128-p2p
cuda=/usr/local/cuda-13.0
root=/root/ct128-nccl-2.28.9-trial
test ! -e "$root"
mkdir -p "$root/nccl" "$root/build" "$root/tmp"
cp -a "$stage/nccl-tests" "$root/src"
ln -s "$stage/nccl-2.28.9/usr/include" "$root/nccl/include"
ln -s "$stage/nccl-2.28.9/usr/lib/x86_64-linux-gnu" "$root/nccl/lib"
export TMPDIR="$root/tmp"
make -C "$root/src/src" -j4 \
    BUILDDIR="$root/build" CUDA_HOME="$cuda" NCCL_HOME="$root/nccl" \
    NVCC_GENCODE="-gencode=arch=compute_86,code=sm_86" "$root/build/all_reduce_perf"
test -x "$root/build/all_reduce_perf"
