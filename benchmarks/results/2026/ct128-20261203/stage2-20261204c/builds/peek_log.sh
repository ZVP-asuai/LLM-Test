#!/bin/bash
# peek_log.sh — образцы строк журнала движка и сервера прогона stage2-20261204c (для разбора effective argv и слотов)
D=/ct128-lab-20261203/runs/stage2-20261204c/pre-0173/3090
date +%H:%M:%S
ls -la "$D" | head -n 20
echo "--- engine.log: started / argv / batch / slots / lookup / sm_86"
grep -n -i -E 'started|argv|--serve|batch|slots|lookup|sm_86|VERIFY_DEVICE' "$D/engine.log" | cut -c1-700 | head -n 30
echo "--- server.log head"
head -n 30 "$D/server.log" | cut -c1-240
echo "--- engine.log head"
head -n 60 "$D/engine.log" | cut -c1-260
