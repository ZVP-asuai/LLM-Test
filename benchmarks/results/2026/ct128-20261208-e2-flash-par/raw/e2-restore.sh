#!/bin/bash
# e2-restore.sh — шаг A: остановить сервер Qwen4 (E1), вернуть Qwen3.8 (tp-базовый профиль 08.12), поднять logtee.
set -u
E1=/root/e1-3080x2
LOG=/root/.cache/qengine/logs
echo "RESTORE_START $(date -Is)"
# 1. остановить Qwen4 (E1)
pkill -f 'server/app[.]py' 2>/dev/null; sleep 8
pkill -f 'logtee[.]py' 2>/dev/null
for i in $(seq 1 24); do
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -rn | head -1)
  [ "${used:-9999}" -lt 100 ] && break; sleep 5
done
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
# 2. вернуть Qwen3.8 (как до E1: tp/auto, те же env, порт 8080)
cd /root/models-dl/QEngine-pr56
QE_DEVICES=0,1 FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 \
FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_BOX_REPORT=1 \
nohup server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" \
  --max-ctx 262144 --vision 1 > "$LOG/manual-restore-$(date +%F-%H%M%S).log" 2>&1 &
SPID=$!
echo "SERVER_PID=$SPID"
# 3. ждать API (до 10 мин)
ok=0
for i in $(seq 1 120); do
  sleep 5
  if curl -sS --max-time 4 http://127.0.0.1:8080/v1/models 2>/dev/null | grep -q '"data"'; then ok=1; break; fi
done
echo "API_UP=$ok $(date -Is)"
[ "$ok" = 1 ] || { echo "RESTORE_FAILED"; exit 1; }
# 4. logtee (ротатор логов, как в исходной сессии) — pid сервера
APID=$(pgrep -f 'server/app[.]py' | head -1)
nohup python3 -I server/logtee.py "$LOG/qwen3.8-flash-next-qengine.log" 64.0 3 "$APID" > /dev/null 2>&1 &
echo "LOGTEE_PID=$! SERVER_APID=$APID"
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.limit --format=csv,noheader
date -Is > $E1/restore.flag
echo "RESTORE_DONE $(date -Is)"
