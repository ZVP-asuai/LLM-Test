#!/bin/bash
# peek_ctl2.sh — чтение исходников Control 0.1.74: parallel_args / parallel_slots / fit_start / request_timings / финальный кусок потока
cd /var/lib/strata-data/ct128-lab-20261204/stage2/ctl/strata-control-0.1.74-linux-x86_64 || exit 2
echo "--- engines.py 805-870"
sed -n '805,870p' serve/server_parts/engines.py
echo "--- engines.py 1070-1100"
sed -n '1070,1100p' serve/server_parts/engines.py
echo "--- vram_fit.py 280-330"
sed -n '280,330p' strata_control/vram_fit.py
echo "--- core.py 400-440"
sed -n '400,440p' serve/server_parts/core.py
echo "--- server.py 7186-7200"
sed -n '7186,7200p' serve/server.py
