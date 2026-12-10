#!/bin/bash
# memguard.sh <порог_байт> <итераций> <интервал_с> -- страховка хоста от global OOM.
# Если free available падает ниже порога, в CT128 пишется файл STOP (стой остановится на безопасной точке),
# потому что следующая жертва оom-killer -- самый толстый процесс, им может быть strata-host в CT130.
set -u
LIMIT=${1:-12000000000}; N=${2:-60}; S=${3:-30}
for i in $(seq 1 "$N"); do
  av=$(free -b | awk "/^Mem:/{print \$7}")
  if [ "$av" -lt "$LIMIT" ]; then
    pct exec 128 -- touch /root/q4lab/STOP
    echo "$(date -Is) GUARD_TRIP available=$av (STOP written)"
    exit 0
  fi
  sleep "$S"
done
echo "$(date -Is) GUARD_EXIT no trip"
