#!/bin/bash
# run-bat-qengine.sh — QEngine A-KF pass 1: батарея v2 + FC + телеметрия (порт 8085).
# Первый запуск сервера включает GEMM-тюнинг — ждём HTTP 200 до 20 мин (как с Seppia 240 с).
cd /root/lab-20261206 || exit 1
pkill -x llama-server 2>/dev/null
pkill -f "server/app.py" 2>/dev/null
sleep 3
cd /root/models-dl/QEngine && setsid server/run.sh 8085 --model /root/models-dl/qengine-akf > /root/lab-20261206/logs/qengine.log 2>&1 &
cd /root/lab-20261206 || exit 1
for i in $(seq 1 600); do [ "$(curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:8085/v1/models)" = "200" ] && break; sleep 2; done
MODEL=$(python3 -c 'import json,urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8085/v1/models"))["data"][0]["id"])' 2>/dev/null)
echo "MODEL_ID=$MODEL"; tail -5 /root/lab-20261206/logs/qengine.log
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-qengine-akf-pass1.csv &
python3 run-battery.py --url http://127.0.0.1:8085/v1 --model "$MODEL" \
  --tasks tasks-v2.json --out results/lab-20261206-qengine-akf-pass1.jsonl 2>&1 | tail -2
touch /tmp/tele.stop; sleep 2
python3 run-tools.py --url http://127.0.0.1:8085/v1 --model "$MODEL" --tasks tasks-fc.json --out results/lab-20261206-qengine-fc.jsonl 2>&1 | tail -5
python3 summarize.py results/lab-20261206-qengine-akf-pass1.jsonl
