#!/bin/bash
# stage2_build.sh <дерево> - GPU LAB, этап 2: сборка движка Strata v0.2.26 из stage2/<дерево> (s2-stock, s3-four,
# s2-staging, s2-pr7015, s2-equal-tail) с теми же опциями конфигурации и настройками юнита, что у контрольной
# сборки REF-0 (qwen-256k/rebase-0223: build-script-original.sh). Отказывается работать во время измерений.
set -eu -o pipefail
test "$(hostname)" = llm-test-128
N=$1
S=/var/lib/strata-data/ct128-lab-20261204/stage2
P=$S/$N
RUN="/usr/sbin/runuser -u strata --"
case "$N" in s2-stock|s3-four|s2-staging|s2-pr7015|s2-equal-tail) ;; *) echo "unknown tree: $N"; exit 2 ;; esac
say() { echo "$(date +%H:%M:%S) $*"; }
[ -f "$P/base-commit.txt" ] || { say "source not prepared: $P"; exit 2; }
[ -e "$P/build" ] && { say "exists: $P/build - not touching it (remove it by hand to rebuild)"; exit 2; }
if pgrep -f "[r]un_matrix.py|[r]un_variant.py|[r]un_quality.py|[a]fter_driver_update.py|[r]un_vram.py" > /dev/null; then
  say "a lab run is active - build refused"; exit 3
fi
GPU_USED=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | awk '{ if ($1 > m) m = $1 } END { print m + 0 }')   # максимум по картам (в CT128 их три)
test "$GPU_USED" -lt 64 || { say "GPU busy (max $GPU_USED MiB) - build refused"; exit 3; }
test "$(df --output=avail -B1 "$S" | tail -1)" -gt 37580963840 || { say "less than 35 GiB free"; exit 5; }
sha256sum -c "$P/patches.sha256" > /dev/null
$RUN git -C "$P/source" diff > /tmp/stage2-applied-now.diff
echo "$(sha256sum < /tmp/stage2-applied-now.diff | cut -d' ' -f1)  $P/applied.diff" | sha256sum -c > /dev/null
rm -f /tmp/stage2-applied-now.diff
test "$($RUN git -C "$P/source" status --short | sort | tr '\n' ' ')" = "$(sort "$P/patched-files.txt" | tr '\n' ' ')"
say "source verified: $($RUN git -C "$P/source" log --oneline -1 | cut -c1-60); $(wc -l < "$P/patched-files.txt") patched files"
mkdir -p "$P/build" && chown strata:strata "$P/build"     # как у REF-0: каталог сборки принадлежит strata (04.12 23:21: иначе cmake не создаёт служебные каталоги)
$RUN cmake -S "$P/source/engine" -B "$P/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  '-DCMAKE_CUDA_ARCHITECTURES=86-real;86-virtual' -DCMAKE_CUDA_COMPILER=/usr/local/cuda/bin/nvcc \
  -DCMAKE_CUDA_FLAGS_RELEASE:STRING= -DSTRATA_ENABLE_CUDA=ON -DSTRATA_GEOMETRY=flash_next -DSTRATA_PORTABLE=ON \
  -DSTRATA_NATIVE_EXPERTS=ON -DSTRATA_OWN_CPU_QUANT=ON -DSTRATA_BUILD_INKLING=OFF -DSTRATA_BUILD_INKLING2=OFF \
  -DSTRATA_BUILD_HY4=OFF -DSTRATA_BUILD_SPLIT=OFF -DSTRATA_BUILD_TESTS=OFF > "$P/configure.log" 2>&1
cp "$P/build/CMakeCache.txt" "$P/CMakeCache.txt"
chown strata:strata "$P/CMakeCache.txt"
say "configured: $(grep -c . "$P/configure.log") lines; unused options: $(grep -A9 'not used' "$P/configure.log" | grep -c '^  -D' || true)"
if grep -A9 'not used' "$P/configure.log" | grep -q '^  -D'; then grep -A9 'not used' "$P/configure.log" | head -n 12; fi
systemd-run --wait --unit="ct128-gpulab-stage2-build-$N" --collect -p User=strata -p Group=strata -p RuntimeMaxSec=3600 \
  -p CPUQuota=800% -p Nice=5 -p NoNewPrivileges=yes -p PrivateTmp=yes -p StandardOutput=append:"$P/build.log" \
  -p StandardError=append:"$P/build.log" /usr/bin/cmake --build "$P/build" --target strata -j 8
test -x "$P/build/strata"
sha256sum "$P/build/strata" > "$P/binary.sha256"
LD_LIBRARY_PATH=/opt/nvidia-host ldd "$P/build/strata" > "$P/ldd.txt"
if grep -q 'not found' "$P/ldd.txt"; then say "BUILD FAILED: unresolved libraries"; exit 4; fi
say "objects: $(grep -c -E '^\[[0-9]+/[0-9]+\] (Building|Linking) ' "$P/build.log"); warnings: $(grep -c -i 'warning' "$P/build.log")"
say "BUILD OK $N: $(cat "$P/binary.sha256")"
