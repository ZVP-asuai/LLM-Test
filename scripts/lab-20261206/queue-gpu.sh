#!/bin/bash
# queue-gpu.sh — сериализация GPU-работ: RustingStrata → PolyStrata → A/B патч-сюиты (после
# окончания компиляции l1..l8). Каждый этап сам снимает чужие движки (один движок на 3090).
cd /root/lab-20261206 || exit 1
bash run-rustingstrata.sh > logs/queue-rust.log 2>&1
bash run-polystrata.sh > logs/queue-poly.log 2>&1
until grep -q PATCHBUILD_DONE logs/build-llama-patch18.log 2>/dev/null; do sleep 60; done
sleep 15   # дать ninja освободить CPU/GPU-устройства
bash run-patch-ab.sh 0 8 > logs/queue-ab.log 2>&1
echo QUEUE_DONE
