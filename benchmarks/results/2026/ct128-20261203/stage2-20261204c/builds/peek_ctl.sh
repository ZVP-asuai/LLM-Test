#!/bin/bash
# peek_ctl.sh — чтение исходников Control 0.1.74 (параллельные запросы, timings) — только чтение, ядро 48.
cd /var/lib/strata-data/ct128-lab-20261204/stage2/ctl/strata-control-0.1.74-linux-x86_64 || exit 2
echo "--- server.py 1085-1100"
sed -n '1085,1100p' serve/server.py
echo "--- server.py 4030-4050"
sed -n '4030,4050p' serve/server.py
echo "--- server.py 4062-4082"
sed -n '4062,4082p' serve/server.py
echo "--- server.py 4108-4114"
sed -n '4108,4114p' serve/server.py
echo "--- definitions"
grep -rn -E 'def parallel_args|def parallel_slots|PARALLEL_MAX *=|def parallel_flag_conflicts|def request_timings|def fit_start' --include='*.py' . | cut -c1-200
