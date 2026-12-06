#!/bin/bash
# run-bat-seppia-ud.sh — Seppia 0.5.0 + UD-IQ4_XS (pass 1 матрицы), батарея v2 + телеметрия.
# Отличие от контрольного прогона 06.12: тот же квант GGUF, что у llama-baseline, и
# включённый native MTP (--drafter mtp); CUDA Graphs по умолчанию (на контроле были выкл).
cd /root/lab-20261206 || exit 1
pkill -x llama-server 2>/dev/null
pkill -x seppia 2>/dev/null
sleep 3
UD=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977
setsid /opt/seppia-050/bin/seppia serve $UD/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf \
  --vision /root/models-dl/UD-Q4_K_XL/mmproj-BF16.gguf \
  --quant kv=seal2 --embed-host --drafter mtp \
  --ctx 262144 --host 127.0.0.1 --port 8083 > logs/seppia-ud.log 2>&1 &
# Seppia с UD-IQ4_XS + native MTP готов ~240 с (замер 06.12): ждём 200 ОК на /v1/models, до 10 мин
for i in $(seq 1 300); do [ "$(curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:8083/v1/models)" = "200" ] && break; sleep 2; done
MODEL=$(python3 -c 'import json,urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8083/v1/models"))["data"][0]["id"])' 2>/dev/null)
echo "MODEL_ID=$MODEL"; tail -3 logs/seppia-ud.log
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-seppia-ud-pass1.csv &
python3 run-battery.py --url http://127.0.0.1:8083/v1 --model "$MODEL" \
  --tasks tasks-v2.json --out results/lab-20261206-seppia-ud-pass1.jsonl 2>&1 | tail -2
touch /tmp/tele.stop; sleep 2
python3 summarize.py results/lab-20261206-seppia-ud-pass1.jsonl
