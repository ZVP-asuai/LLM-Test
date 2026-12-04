#!/bin/bash
# peek_build3.sh — рецепт REF-0: build-script-original.sh и build-port-legacy.sh (как собирались REF-0 и port-legacy)
Q=/var/lib/strata-data/ct128-lab-20261130/qwen-256k
date +%H:%M:%S
echo "=== final-qualified-20261130/build-script-original.sh"; cat "$Q/final-qualified-20261130/build-script-original.sh"
echo; echo "=== build-port-legacy.sh"; cat "$Q/build-port-legacy.sh"
echo; echo "=== port-legacy build facts"
ls -la "$Q/port-legacy" | head -n 20
grep -E '^(CMAKE_BUILD_TYPE|CMAKE_CUDA_FLAGS[A-Z_]*|CMAKE_CUDA_ARCHITECTURES|CMAKE_CXX_FLAGS[A-Z_]*|CMAKE_C_FLAGS[A-Z_]*|STRATA_[A-Z_0-9]+):' "$Q/port-legacy/build/CMakeCache.txt" 2>/dev/null | cut -c1-200
echo "--- diff of the two CMakeCache (flags only)"
diff <(grep -E '^(CMAKE_[A-Z_]*FLAGS[A-Z_]*|CMAKE_CUDA_ARCH[A-Z_]*|STRATA_[A-Z_0-9]+):' "$Q/rebase-0223/build/CMakeCache.txt" | sort) <(grep -E '^(CMAKE_[A-Z_]*FLAGS[A-Z_]*|CMAKE_CUDA_ARCH[A-Z_]*|STRATA_[A-Z_0-9]+):' "$Q/port-legacy/build/CMakeCache.txt" 2>/dev/null | sort) | cut -c1-200
echo "--- port-legacy configure.log"; cat "$Q/port-legacy/configure.log" 2>/dev/null | grep -v -E 'Detecting|Check for working|Performing Test' | cut -c1-200
echo "--- port-legacy build.log tail/time"; tail -n 3 "$Q/port-legacy/build.log" 2>/dev/null | cut -c1-150; ls -la --time-style=full-iso "$Q/port-legacy/build.log" "$Q/port-legacy/configure.log" 2>/dev/null
