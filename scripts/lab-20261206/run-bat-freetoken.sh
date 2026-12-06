#!/bin/bash
# run-bat-freetoken.sh — FreeToken 0.2.3 (wheels v0.2.3, src bd210ed + патчи порта) профиль
# freetoken-fused (эксперты на GPU, mmproj-F16 в host, MTP_STEPS=3, ctx 57344) — батарея v2 + FC + телеметрия.
# Первый старт компилирует CUDA-ядра (несколько минут) — ждём HTTP 200 на /v1/models до 30 мин.
cd /root/lab-20261206 || exit 1
pkill -f "server/app.py" 2>/dev/null   # снять QEngine (один движок на 3090)
pkill -f "venv/bin/ft serve" 2>/dev/null
sleep 5
R=/root/models-dl/qwen4-freetoken-mtp/runtime
I=$R/runtimes/freetoken
MODEL=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf
MTP=/root/models-dl/freetoken-models/MTP/mtp-Qwen4-35B-A3B-Q8_0.gguf
MMPROJ=/root/models-dl/freetoken-models/mmproj-F16.gguf
KEY=/root/lab-20261206/qwen4-api.key
[ -s "$KEY" ] || (umask 077; openssl rand -hex 32 > "$KEY")
export CUDA_HOME=/usr/local/cuda-13.5 PORT=8086
cd "$R" && setsid ./serve-linux.sh freetoken-fused "$I" "$MODEL" "$KEY" "$MTP" "$MMPROJ" > /root/lab-20261206/logs/freetoken.log 2>&1 &
cd /root/lab-20261206 || exit 1
K=$(cat "$KEY")
code=0
for i in $(seq 1 900); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 3 -H "Authorization: Bearer $K" http://127.0.0.1:8086/v1/models)
  [ "$code" = "200" ] && break
  sleep 2
done
echo "MODELS_READY=$code after ${i} tries"
# /v1/models отвечает до загрузки модели; ждём реальное completion (первый запрос собирает
# flashinfer-JIT — до 10 мин)
ok=0
for i in $(seq 1 30); do
  R=$(curl -s -m 600 -H "Authorization: Bearer $K" -H "Content-Type: application/json" \
    -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"Ответь одним словом: 2+2=?"}],"max_tokens":16}' \
    http://127.0.0.1:8086/v1/chat/completions)
  echo "$R" | grep -q '"choices"' && { ok=1; break; }
  sleep 20
done
echo "SMOKE=$ok"; tail -4 /root/lab-20261206/logs/freetoken.log
[ "$ok" = "1" ] || exit 1
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-freetoken-pass1.csv &
python3 run-battery.py --url http://127.0.0.1:8086/v1 --model qwen4-35b-a3b --key "$K" \
  --tasks tasks-v2.json --out results/lab-20261206-freetoken-pass1.jsonl 2>&1 | tail -2
touch /tmp/tele.stop; sleep 2
python3 run-tools.py --url http://127.0.0.1:8086/v1 --model qwen4-35b-a3b --key "$K" --tasks tasks-fc.json --out results/lab-20261206-freetoken-fc.jsonl 2>&1 | tail -5
python3 summarize.py results/lab-20261206-freetoken-pass1.jsonl
