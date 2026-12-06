#!/bin/bash
# start-qengine.sh — QEngine 1.7.3 (исходная сборка, sm_86) + чекпойнт A-KF, 1×RTX 3090, порт 8085.
# QE_DEVICES=0 → CUDA_VISIBLE_DEVICES=0 (run.sh делает сам). API только на 127.0.0.1.
# Первый запуск: загрузка ~25G в VRAM + тюнинг GEMM (кэш ~/.cache/qengine) — готовности ждать с проверкой HTTP.
cd /root/models-dl/QEngine || exit 1
pkill -f "server/app.py" 2>/dev/null
sleep 3
export QE_DEVICES=0
setsid server/run.sh 8085 --model /root/models-dl/qengine-akf > /root/lab-20261206/logs/qengine.log 2>&1 &
echo STARTED
