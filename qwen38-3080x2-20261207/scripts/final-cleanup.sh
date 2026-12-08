#!/bin/bash
# Post-comparison cleanup: stop Strata server, stop telemetry
set -u
export PATH=$HOME/.local/bin:$PATH
D=/root/qe-lab/results/final
echo "CLEANUP_START $(date -Is)"
strata launch --stop 2>&1 | tail -3
sleep 3
pkill -f "telemon.sh" 2>/dev/null
pkill -f "strata" 2>/dev/null
sleep 3
echo "=== GPU STATE ==="
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.limit --format=csv,noheader
echo "CLEANUP_DONE $(date -Is)"