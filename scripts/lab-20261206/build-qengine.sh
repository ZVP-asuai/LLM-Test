#!/bin/bash
# build-qengine.sh — python3-pip (apt) + сборка C++/CUDA библиотек QEngine (cmake+ninja, sm_86) + python-зависимости сервера.
# torch не ставим: он нужен только для vision (--vision 1), тексту fastapi/uvicorn/tokenizers/llguidance достаточно.
set -u
export PATH=/usr/local/cuda-13.5/bin:$PATH
LOG=/root/lab-20261206/logs/build-qengine.log
cd /root/models-dl/QEngine || exit 1
{ echo "=== apt python3-pip $(date) ==="; } >> "$LOG"
apt-get install -y python3-pip >> "$LOG" 2>&1 || { apt-get update >> "$LOG" 2>&1; apt-get install -y python3-pip >> "$LOG" 2>&1; }
echo "PIP_EXIT=$?" >> "$LOG"
python3 -m pip --version >> "$LOG" 2>&1
echo "=== cmake configure $(date) ===" >> "$LOG"
cmake -B build -G Ninja -DCMAKE_CUDA_ARCHITECTURES=86 >> "$LOG" 2>&1
echo "CMAKE_EXIT=$?" >> "$LOG"
echo "=== build $(date) ===" >> "$LOG"
cmake --build build >> "$LOG" 2>&1
echo "BUILD_EXIT=$?" >> "$LOG"
echo "=== pip requirements (без torch) $(date) ===" >> "$LOG"
grep -v '^torch' requirements.txt > /tmp/qengine-req-notorch.txt
python3 -m pip install --break-system-packages -r /tmp/qengine-req-notorch.txt >> "$LOG" 2>&1
echo "REQ_EXIT=$?" >> "$LOG"
echo "QENGINE_BUILD_DONE" >> "$LOG"
