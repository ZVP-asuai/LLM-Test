#!/bin/bash
# run-soak.sh -- soak 60 мин на финальном профиле (движок под постоянным юнитом; Q4_EXTRA совпадает с
# current-engine.json, чтобы battery не перезапускала движок; Q4_UUID -- карта телеметрии GPU-af8d5c12).
cd /root/q4lab || exit 2
export Q4_UUID=GPU-af8d5c12-56b0-619b-6a48-f7e2d33057c9
export Q4_EXTRA="{\"FLASH_PAR\": \"tp\", \"QE_DEVICES\": \"0,1\", \"FLASH_KV_BITS\": \"4\", \"FLASH_MAX_SEQS\": \"2\", \"QE_REASONING_EFFORT\": \"xhigh\", \"--max-ctx=512K\": \"\"}"
echo "=== soak 60min start $(date -Is) ==="
python3 q4_bench.py battery --pl 260 --sweep soak --minutes 60
echo "=== soak end $(date -Is) ==="
echo SOAK_DONE
