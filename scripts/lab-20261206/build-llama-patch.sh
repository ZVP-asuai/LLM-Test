#!/bin/bash
# build-llama-patch.sh — 9 уровней lab-ветки alchemistkiv/llama.cpp qwen4-3090-lab:
# уровень K = HEAD~(8-K) (K=0 — база 59b7165, K=8 — HEAD 5940a7d). Один чекаут = одна
# сборка llama-server+llama-bench; артефакты в /root/models-dl/llama-patch-builds/l$K/.
# Сборка только CPU (nvcc 13.5, sm_86) — безопасно гонять параллельно с GPU-батареями.
set -u
SRC=/root/models-dl/llama.cpp-q4lab
OUT=/root/models-dl/llama-patch-builds
mkdir -p "$OUT"
STARTK=${1:-0}; ENDK=${2:-8}
git -C "$SRC" checkout -q qwen4-3090-lab || { echo BRANCH_CHECKOUT_FAIL; exit 1; }
for K in $(seq "$STARTK" "$ENDK"); do
  REV=$(git -C "$SRC" rev-parse "qwen4-3090-lab~$((8-K))" 2>/dev/null) || { echo "L$K REV_FAIL"; break; }
  git -C "$SRC" checkout -q "$REV" || { echo "L$K CHECKOUT_FAIL"; break; }
  cmake -S "$SRC" -B "$SRC/build" -G Ninja \
    -DGGML_CUDA=ON -DCMAKE_CUDA_COMPILER=/usr/local/cuda-13.5/bin/nvcc \
    -DCMAKE_CUDA_ARCHITECTURES=86 -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF \
    > "$OUT/l$K-cmake.log" 2>&1
  rc=$?
  [ $rc -ne 0 ] && { echo "L$K CMAKE_FAIL rc=$rc"; tail -5 "$OUT/l$K-cmake.log"; break; }
  ninja -C "$SRC/build" llama-server llama-bench -j 12 > "$OUT/l$K-ninja.log" 2>&1
  rc=$?
  if [ $rc -ne 0 ]; then echo "L$K NINJA_FAIL rc=$rc"; tail -20 "$OUT/l$K-ninja.log"; break; fi
  mkdir -p "$OUT/l$K"
  cp -a "$SRC/build/bin/." "$OUT/l$K/" || { echo "L$K CP_FAIL"; break; }
  echo "L$K OK rev=$REV $(date +%H:%M:%S)"
done
echo PATCHBUILD_DONE
