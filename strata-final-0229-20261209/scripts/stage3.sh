#!/bin/bash
# stage3.sh — финальный юнит на :8080: старт с загрузкой модели при старте и проверкой готовности по VRAM, проверка
# контекста 256K, заданное число минут последовательных запросов (по умолчанию 15), остановка с замером времени.
# Страховка: если сценарий погибнет, через 45 минут юнит останавливается и прод возвращается прежним конфигом.
F=/var/lib/strata-data/final-20261209
MIN=${1:-15}
echo "STAGE3 start $(date +%T) minutes=$MIN"
( sleep 2700; systemctl stop strata-final; bash /root/strata-research-20261208/c5-arm-restore.sh config-run-pin.json ) > $F/tests/deadman3.log 2>&1 &
echo $! > $F/tests/.deadman.pid
systemctl stop strata-restored 2>/dev/null; systemctl reset-failed strata-final 2>/dev/null; sleep 5
T0=$(date +%s%3N); systemctl start strata-final; RC=$?; T1=$(date +%s%3N)
echo "START rc=$RC ms=$((T1 - T0)) $(date +%T)"
systemctl show strata-final -p ActiveState -p SubState -p NRestarts -p MainPID -p ExecMainStartTimestamp -p Result
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.draw --format=csv,noheader
ELOG=$(python3 -c "import json;print(json.load(open('$F/config-final.json'))['log'])")
echo "ELOG=$ELOG"
journalctl -u strata-final --no-pager -n 6 2>/dev/null | cut -c1-220
python3 $F/bin/final-needle.py --port 8080 --elog "$ELOG" --out $F/tests --tag final
python3 $F/bin/final-soak.py --port 8080 --unit strata-final --minutes "$MIN" --out $F/tests --tag final
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.draw --format=csv,noheader
free -g | head -2
T0=$(date +%s%3N); systemctl stop strata-final; RC=$?; T1=$(date +%s%3N)
echo "STOP rc=$RC ms=$((T1 - T0)) $(date +%T)"
systemctl show strata-final -p ActiveState -p SubState -p Result -p ExecMainStatus -p ExecMainCode -p NRestarts
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
kill "$(cat $F/tests/.deadman.pid)" 2>/dev/null
echo "--- journal tail:"; journalctl -u strata-final --no-pager -n 15 2>/dev/null | cut -c1-220
echo "--- server.log tail:"; tail -n 12 $F/logs/server.log | cut -c1-220
echo "--- engine.log tail:"; tail -n 6 "$ELOG" | cut -c1-220
echo "STAGE3_END $(date +%T)"
