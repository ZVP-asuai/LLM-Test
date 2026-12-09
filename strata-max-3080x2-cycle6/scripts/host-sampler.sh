#!/bin/bash
# host-sampler.sh <SECS> <OUT> — секундный сборник роли host на Proxmox HOST (только чтение /proc и /sys, на хосте ничего не создаётся).
# Программа уходит через stdin, строки JSON — в stdout, сохраняются локально в <OUT>.
SECS=$1; OUT=$2
echo "HOST_SAMPLER_START $(date +%T) secs=$SECS"
ssh -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15 proxmox "python3 - --role host --secs $SECS" < "$(dirname "$0")/c6-sample.py" > "$OUT"
echo "HOST_SAMPLER_END $(date +%T) lines=$(wc -l < "$OUT")"
