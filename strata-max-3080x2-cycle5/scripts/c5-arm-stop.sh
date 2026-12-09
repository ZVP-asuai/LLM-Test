#!/bin/bash
# c5-arm-stop.sh <TAG> — CT128 (через pct exec 128): остановить armed-экземпляр, снять лог движка за его время работы.
# Прод не восстанавливает (это делает c5-arm-restore.sh).
TAG=${1:-ARM}
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208
D=/root/strata-research-20261208
LOGF=$R/server.log; UNIT=strata-c2
echo "ARM_STOP $TAG $(date +%T)"
kill "$(cat $D/.wd5-ARM 2>/dev/null)" 2>/dev/null
systemctl stop $UNIT 2>/dev/null; sleep 8
n0=$(cat $D/.n0-ARM-$TAG 2>/dev/null || echo 1)
tail -n +$((n0+1)) "$LOGF" | grep -aE "PCIe share|diag-pool|generated in|CPU workers|pool workers|aux|resident|free with|out of memory|error|unrecognized|unknown option|Traceback" | cut -c1-420 > "$D/c5-log-ARM-$TAG.txt"
grep -aE "pool workers on logical|aux cpus|unrecognized|unknown option|Traceback|out of memory" "$D/c5-log-ARM-$TAG.txt" | sort -u | head -4 | cut -c1-300
grep -a "PCIe share" "$D/c5-log-ARM-$TAG.txt" | tail -n 2 | cut -c1-210
nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used --format=csv,noheader
echo "temp_max=$(awk '$2==u{if($3>m)m=$3} END{print m}' u="$TAG" $D/c5-temp-ARM.log) $(grep -c THERMAL_STOP $D/c5-temp-ARM.log) thermal_stops_total"
echo "ARM_STOPPED $TAG $(date +%T)"
