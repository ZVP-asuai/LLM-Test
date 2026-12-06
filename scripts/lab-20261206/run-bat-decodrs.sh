#!/bin/bash
# run-bat-decodrs.sh — decodrs (Rust, PTX-ядра, без CUDA-рантайма) UD-IQ4_XS pass 1: батарея v2 + FC + телеметрия.
# Профиль — plain (без DECODRS_Q4_DFLASH; DFlash2 — отдельный флаговый вариант после baseline).
# Порт 8087, ctx 65536 (longdoc-32k + запас). Ключ не нужен (--api-key не задан).
cd /root/lab-20261206 || exit 1
pkill -f "venv/bin/ft serve" 2>/dev/null
pkill -x decodrs-server 2>/dev/null
sleep 5
D=/root/models-dl/decodrs
UD=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977
setsid "$D/target/release/decodrs-server" -m "$UD/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf" \
  -c 65536 --snapshots 4 --host 127.0.0.1 --port 8087 > logs/decodrs.log 2>&1 &
code=0
for i in $(seq 1 300); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:8087/v1/models)
  [ "$code" = "200" ] && break
  sleep 2
done
echo "READY=$code after ${i} tries"; tail -4 logs/decodrs.log
[ "$code" = "200" ] || exit 1
MODEL=$(python3 -c 'import json,urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8087/v1/models"))["data"][0]["id"])' 2>/dev/null)
echo "MODEL_ID=$MODEL"
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-decodrs-pass1.csv &
python3 run-battery.py --url http://127.0.0.1:8087/v1 --model "$MODEL" \
  --tasks tasks-v2.json --out results/lab-20261206-decodrs-pass1.jsonl 2>&1 | tail -2
touch /tmp/tele.stop; sleep 2
python3 run-tools.py --url http://127.0.0.1:8087/v1 --model "$MODEL" --tasks tasks-fc.json --out results/lab-20261206-decodrs-fc.jsonl 2>&1 | tail -5
python3 summarize.py results/lab-20261206-decodrs-pass1.jsonl
