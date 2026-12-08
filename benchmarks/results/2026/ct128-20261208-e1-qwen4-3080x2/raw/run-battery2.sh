#!/bin/bash
# e1-battery2.sh — повтор батареи после завершения chain2: ручной запуск сервера Qwen4, батарея, флаг.
set -u
E1=/root/e1-3080x2
while [ ! -f $E1/chain2.flag ]; do sleep 15; done
echo "CHAIN2_SEEN $(date -Is)"
cd /root/models-dl/QEngine-174
QE_DEVICES=0,1 FLASH_KV_BITS=4 FLASH_MAX_SEQS=1 QE_REASONING_EFFORT=xhigh \
nohup server/run.sh 8085 --model /root/models-dl/qengine-akf --vision 1 --max-ctx 262144 \
  > $E1/server-manual-e1.log 2>&1 &
SPID=$!
echo "MANUAL_SERVER_PID=$SPID $(date -Is)"
ok=0
for i in $(seq 1 120); do
  sleep 5
  if curl -sS --max-time 4 http://127.0.0.1:8085/v1/models 2>/dev/null | grep -q '"data"'; then ok=1; break; fi
done
echo "API_UP=$ok $(date -Is)"
if [ "$ok" != 1 ]; then echo "BATTERY2_FAILED_NO_API"; tail -5 $E1/server-manual-e1.log; date -Is > $E1/battery2.flag; exit 1; fi
python3 $E1/s10-battery-e1.py --url http://127.0.0.1:8085/v1 --variant qwen4-3080x2-e1-retry --outdir $E1/battery-3080x2-retry > $E1/logs-battery-retry.log 2>&1
echo "BATTERY_RETRY_EXIT=$? $(date -Is)"
tail -4 $E1/logs-battery-retry.log
date -Is > $E1/battery2.flag
echo "BATTERY2_DONE $(date -Is)"
