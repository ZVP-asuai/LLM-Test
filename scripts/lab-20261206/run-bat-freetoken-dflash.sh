#!/bin/bash
# run-bat-freetoken-dflash.sh — FreeToken 0.2.3 профиль freetoken-dflash2
# (DFlash2 draft из HF-директории, FREETOKEN_QWEN4_DFLASH_FEATURES=attention, ctx 57344,
#  mmproj-F16 в host) — батарея v2 + FC + телеметрия. Сравнение с freetoken-fused (MTP).
cd /root/lab-20261206 || exit 1
pkill -f "server/app.py" 2>/dev/null   # снять QEngine (один движок на 3090)
pkill -f "venv/bin/ft serve" 2>/dev/null
sleep 5
R=/root/models-dl/qwen4-freetoken-mtp/runtime
I=$R/runtimes/freetoken
MODEL=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf
DFLASH=/root/models-dl/freetoken-models/dflash2
MMPROJ=/root/models-dl/freetoken-models/mmproj-F16.gguf
KEY=/root/lab-20261206/qwen4-api.key
[ -s "$KEY" ] || (umask 077; openssl rand -hex 32 > "$KEY")
export CUDA_HOME=/usr/local/cuda-13.5 PORT=8086 FREETOKEN_QWEN4_DFLASH_FEATURES=attention
cd "$R" && setsid ./serve-linux.sh freetoken-dflash2 "$I" "$MODEL" "$KEY" "$DFLASH" "$MMPROJ" > /root/lab-20261206/logs/freetoken-dflash.log 2>&1 &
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
  R2=$(curl -s -m 600 -H "Authorization: Bearer $K" -H "Content-Type: application/json" \
    -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"Ответь одним словом: 2+2=?"}],"max_tokens":16}' \
    http://127.0.0.1:8086/v1/chat/completions)
  echo "$R2" | grep -q '"choices"' && { ok=1; break; }
  sleep 20
done
echo "SMOKE=$ok"; tail -4 /root/lab-20261206/logs/freetoken-dflash.log
[ "$ok" = "1" ] || { echo BAT_FTD_DONE; exit 1; }
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-freetoken-dflash.csv &
python3 run-battery.py --url http://127.0.0.1:8086/v1 --model qwen4-35b-a3b --key "$K" \
  --tasks tasks-v2.json --out results/lab-20261206-freetoken-dflash2.jsonl 2>&1 | tail -2
touch /tmp/tele.stop; sleep 2
python3 run-tools.py --url http://127.0.0.1:8086/v1 --model qwen4-35b-a3b --key "$K" --tasks tasks-fc.json --out results/lab-20261206-freetoken-dflash2-fc.jsonl 2>&1 | tail -5
python3 summarize.py results/lab-20261206-freetoken-dflash2.jsonl
echo BAT_FTD_DONE
