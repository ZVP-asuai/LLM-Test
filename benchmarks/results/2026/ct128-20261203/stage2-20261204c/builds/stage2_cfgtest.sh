#!/bin/bash
# stage2_cfgtest.sh — пробная конфигурация движка v0.2.26 (s2-stock) с опциями рецепта REF-0 в черновой каталог:
# проверка имён опций и подсчёт шагов сборки (сухой прогон ninja). Сборки нет; одно ядро, низкий приоритет.
set -eu -o pipefail
test "$(hostname)" = llm-test-128
S=/var/lib/strata-data/ct128-lab-20261204/stage2
P=$S/s2-stock
B=$S/cfgtest-build
RUN="/usr/sbin/runuser -u strata --"
rm -rf "$B"
mkdir -p "$B" && chown strata:strata "$B"          # как у REF-0: каталог сборки принадлежит strata (иначе cmake не создаёт служебные каталоги)
say() { echo "$(date +%H:%M:%S) $*"; }
say "cmake $(cmake --version | head -1 | cut -c1-40); ninja $(ninja --version); nvcc $(/usr/local/cuda/bin/nvcc --version | tail -1 | cut -c14-)"
$RUN taskset -c 48 nice -n 19 cmake -S "$P/source/engine" -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  '-DCMAKE_CUDA_ARCHITECTURES=86-real;86-virtual' -DCMAKE_CUDA_COMPILER=/usr/local/cuda/bin/nvcc \
  -DCMAKE_CUDA_FLAGS_RELEASE:STRING= -DSTRATA_ENABLE_CUDA=ON -DSTRATA_GEOMETRY=flash_next -DSTRATA_PORTABLE=ON \
  -DSTRATA_NATIVE_EXPERTS=ON -DSTRATA_OWN_CPU_QUANT=ON -DSTRATA_BUILD_INKLING=OFF -DSTRATA_BUILD_INKLING2=OFF \
  -DSTRATA_BUILD_HY4=OFF -DSTRATA_BUILD_SPLIT=OFF -DSTRATA_BUILD_TESTS=OFF > "$S/cfgtest.log" 2>&1 || true
say "configure exit; log $(wc -l < "$S/cfgtest.log") lines"
grep -n -i -E 'error|not used|warning|Manually-specified|CMAKE_BUILD_TYPE|CMAKE_CUDA_ARCHITECTURES|STRATA_' "$S/cfgtest.log" | cut -c1-200 | head -n 60
if [ -f "$B/build.ninja" ]; then
  say "steps (all targets): $($RUN ninja -C "$B" -n 2>/dev/null | tail -n 1)"
  say "steps (strata target): $($RUN ninja -C "$B" -n strata 2>/dev/null | tail -n 1)"
  grep -c -E '^build .*\.cu(\.o|\.obj)' "$B/build.ninja" | sed 's/^/cuda objects: /'
  grep -c -E '^build .*\.cpp\.o' "$B/build.ninja" | sed 's/^/cpp objects: /'
  grep -E '^  FLAGS = |^  CUDA_FLAGS = |^  DEFINES = ' "$B/build.ninja" | sort | uniq -c | sort -rn | head -n 6 | cut -c1-400
  $RUN grep -E 'CMAKE_BUILD_TYPE|CMAKE_CUDA_FLAGS|CMAKE_CUDA_ARCHITECTURES|STRATA_[A-Z_0-9]+:' "$B/CMakeCache.txt" | grep -v -E '=OFF$|-NOTFOUND' | head -n 60
fi
rm -rf "$B"
say "CFGTEST_DONE"
