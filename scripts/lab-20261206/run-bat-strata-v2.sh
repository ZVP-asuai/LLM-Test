#!/bin/bash
# run-bat-strata-v2.sh — Strata q4_lite (Balanced+PLE+MTP+Vision, 512K), батарея v2 (pass 2).
# Обязателен XDG_DATA_HOME=/opt/strata-0228/.local/share, иначе терминал не видит движок.
cd /root/lab-20261206 || exit 1
pkill -x llama-server 2>/dev/null
pkill -x seppia 2>/dev/null
pkill -f q4-lite 2>/dev/null || true
sleep 3
export XDG_DATA_HOME=/opt/strata-0228/.local/share
export PATH=/opt/strata-0228/.local/bin:$PATH
setsid strata serve --profile /root/lab-20261206/strata-q4lite.json --output jsonl > logs/strata-serve-v2.log 2>&1 &
for i in $(seq 1 150); do [ "$(curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:8082/v1/models)" = "200" ] && break; sleep 2; done
MODEL=$(python3 -c 'import json,urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8082/v1/models"))["data"][0]["id"])' 2>/dev/null)
echo "MODEL_ID=$MODEL"
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-strata-v2-pass1.csv &
python3 run-battery.py --url http://127.0.0.1:8082/v1 --model "$MODEL" \
  --tasks tasks-v2.json --out results/lab-20261206-strata-v2-pass1.jsonl 2>&1 | tail -1
touch /tmp/tele.stop; sleep 2
python3 summarize.py results/lab-20261206-strata-v2-pass1.jsonl
