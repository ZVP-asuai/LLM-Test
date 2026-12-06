#!/bin/bash
# build-qengine2.sh — фикс сборки QEngine под CUDA 13.5:
# 1) cuda_profiler_api.h удалён из тулкита 13.5 (dpkg -L cuda-cudart-dev-13-5: 0 profiler);
#    cudaProfilerStart/Stop объявлены в driver_types.h — подсовываем shim-заголовок.
# 2) pip: debian rich без RECORD -> ставим requirements с --ignore-installed (torch исключён — только vision).
set -u
export PATH=/usr/local/cuda-13.5/bin:$PATH
LOG=/root/lab-20261206/logs/build-qengine.log
printf '#pragma once\n/* CUDA 13.5: cuda_profiler_api.h выведен из тулкита; cudaProfilerStart/Stop
   объявлены в driver_types.h (куда их перенёс NVIDIA). Shim для исходников QEngine. */\n#include <driver_types.h>\n' > /usr/local/cuda-13.5/include/cuda_profiler_api.h
cd /root/models-dl/QEngine || exit 1
{ echo "=== resume build $(date) ==="; } >> "$LOG"
cmake --build build >> "$LOG" 2>&1
echo "BUILD_EXIT=$?" >> "$LOG"
{ echo "=== pip requirements ignore-installed $(date) ==="; } >> "$LOG"
python3 -m pip install --break-system-packages --ignore-installed -r /tmp/qengine-req-notorch.txt >> "$LOG" 2>&1
echo "REQ_EXIT=$?" >> "$LOG"
echo "QENGINE_BUILD2_DONE" >> "$LOG"
