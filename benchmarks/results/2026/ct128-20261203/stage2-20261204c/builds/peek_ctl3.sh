#!/bin/bash
# peek_ctl3.sh — Control 0.1.74: как timings попадают в SSE-поток chat.completions; cpuset контейнера; ход прогона
cd /var/lib/strata-data/ct128-lab-20261204/stage2/ctl/strata-control-0.1.74-linux-x86_64 || exit 2
echo "--- server.py 7440-7462"
sed -n '7440,7462p' serve/server.py
echo "--- grep timings in stream writers"
grep -n -E 'x-strata|"timings"\]|timings=|include_timings|X-Timings|x-timings' serve/server.py serve/server_parts/*.py | cut -c1-180 | head -n 40
echo "--- cpuset"
date +%H:%M:%S; cat /sys/fs/cgroup/cpuset.cpus.effective; nproc; free -g | sed -n '1,2p'
echo "--- run"
grep -E '^(RESULT|MODE|SESSION|GUARD|COMPLETE)' /ct128-lab-20261203/logs/stage2-20261204c-pre-0173.log | tail -n 6 | cut -c1-200
cat /ct128-lab-20261203/logs/stage2-20261204c-batch.log | cut -c1-200
