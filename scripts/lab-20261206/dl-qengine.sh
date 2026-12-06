#!/bin/bash
# dl-qengine.sh — pip bootstrap + скачивание A-KF checkpoint QEngine + клон репозитория.
# weights ~20G (base + ~40 experts + prior) на диск контейнера /root/models-dl.
# huggingface_hub snapshot_download надёжнее aria2c на HF Xet-CDN (у aria2c был 416).
export PATH=/usr/local/cuda-13.5/bin:$PATH
LOG=/root/lab-20261206/logs/dl-qengine.log
python3 -m ensurepip --upgrade >"$LOG" 2>&1
python3 -m pip install --quiet --user huggingface_hub >>"$LOG" 2>&1
echo "PIP_EXIT=$?" >>"$LOG"
export HF_HOME=/root/models-dl/.hf
python3 -c "
from huggingface_hub import snapshot_download
p = snapshot_download('bpx03/Qwen4-35B-A3B-KF4-DenseINT8-QEngine',
                      local_dir='/root/models-dl/qengine-akf')
print('CKPT_DIR', p)
" >>"$LOG" 2>&1
echo "SNAPSHOT_EXIT=$?" >>"$LOG"
cd /root/models-dl && rm -rf QEngine && git clone --depth 1 https://github.com/bpx03/QEngine.git >>"$LOG" 2>&1
echo "CLONE_EXIT=$?" >>"$LOG"
echo "QENGINE_DL_DONE" >>"$LOG"
