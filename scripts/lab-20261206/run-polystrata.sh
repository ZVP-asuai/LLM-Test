#!/bin/bash
# run-polystrata.sh — PolyStrata (engine strata, family qwen4, UD-IQ4_XS из gguf-dir),
# порт 8080, ctx 65536 из конфига setup: батарея v2 + FC + телеметрия.
cd /root/lab-20261206 || exit 1
pkill -f "venv/bin/ft serve" 2>/dev/null
pkill -f decodrs-server 2>/dev/null
pkill -x llama-server 2>/dev/null
pkill -f "server/app.py" 2>/dev/null
pkill -x rustingstrata 2>/dev/null
sleep 5
setsid /root/models-dl/PolyStrata/run-qwen4-ud-iq4_xs.sh > /root/lab-20261206/logs/polystrata.log 2>&1 < /dev/null &
MID=""
for i in $(seq 1 900); do
  MID=$(curl -s -m 3 http://127.0.0.1:8080/v1/models | grep -o '"id":"[^"]*"' | head -1 | cut -d'"' -f4)
  [ -n "$MID" ] && break
  sleep 2
done
echo "MODELS_READY MID=$MID after ${i} tries"
ok=0
for i in $(seq 1 30); do
  R2=$(curl -s -m 300 -H "Content-Type: application/json" \
    -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"Ответь одним словом: 2+2=?"}],"max_tokens":16}' \
    http://127.0.0.1:8080/v1/chat/completions)
  echo "$R2" | grep -q '"choices"' && { ok=1; break; }
  sleep 15
done
echo "SMOKE=$ok"; tail -3 /root/lab-20261206/logs/polystrata.log
[ "$ok" = "1" ] || { echo POLY_DONE; exit 1; }
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-polystrata-pass1.csv &
python3 run-battery.py --url http://127.0.0.1:8080/v1 --model qwen4-35b-a3b \
  --tasks tasks-v2.json --out results/lab-20261206-polystrata-pass1.jsonl 2>&1 | tail -2
touch /tmp/tele.stop; sleep 2
python3 run-tools.py --url http://127.0.0.1:8080/v1 --model qwen4-35b-a3b --tasks tasks-fc.json --out results/lab-20261206-polystrata-fc.jsonl 2>&1 | tail -5
python3 summarize.py results/lab-20261206-polystrata-pass1.jsonl
echo POLY_DONE
