#!/bin/bash
# run-bat-ud.sh — батарея v2 на llama.cpp + UD-IQ4_XS (pass 1 матрицы) с телеметрией.
cd /root/lab-20261206 || exit 1
for i in $(seq 1 150); do curl -s http://127.0.0.1:8081/health 2>/dev/null | grep -q '"status":"ok"' && break; sleep 2; done
curl -s http://127.0.0.1:8081/health || { echo NO_HEALTH; tail -20 logs/llama-ud.log; exit 2; }
UD=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-llama-ud-pass1.csv &
python3 run-battery.py --url http://127.0.0.1:8081/v1 \
  --model $UD/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf \
  --tasks tasks-v2.json --out results/lab-20261206-llama-ud-pass1.jsonl 2>&1 | tail -2
touch /tmp/tele.stop
sleep 2
python3 summarize.py results/lab-20261206-llama-ud-pass1.jsonl
