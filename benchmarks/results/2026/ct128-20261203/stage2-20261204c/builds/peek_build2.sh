#!/bin/bash
# peek_build2.sh — журнал конфигурации REF-0 (рецепт) и сведения о сборке (число шагов, время)
Q=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223
date +%H:%M:%S
echo "--- configure.log"; cat "$Q/configure.log" | cut -c1-220
echo "--- build.log head"; head -n 12 "$Q/build.log" | cut -c1-200
echo "--- build.log tail"; tail -n 6 "$Q/build.log" | cut -c1-200
echo "--- objects"; grep -c -E '^\[[0-9]+/[0-9]+\] (Building|Linking) ' "$Q/build.log"
echo "--- CMakeCache flags"; grep -E '^(CMAKE_BUILD_TYPE|CMAKE_CUDA_FLAGS[A-Z_]*|CMAKE_CUDA_ARCHITECTURES|CMAKE_CXX_FLAGS[A-Z_]*|CMAKE_CUDA_COMPILER|STRATA_[A-Z_0-9]+):' "$Q/build/CMakeCache.txt" | grep -v -E '=OFF$|-NOTFOUND' | cut -c1-300
echo "--- build-script files"; ls -la /var/lib/strata-data/ct128-lab-20261130/qwen-256k/ | grep -i -E 'script|\.sh' | head; find /var/lib/strata-data/ct128-lab-20261130 -maxdepth 3 -name '*build*.sh' 2>/dev/null | head
