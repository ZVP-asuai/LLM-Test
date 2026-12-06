#!/bin/bash
# run-rustingstrata.sh — RustingStrata 1.6.0 (Rust, GPU+Cpu experts) UD-IQ4_XS:
# serve --gpu --ctx 65536 --mtp 2, порт 8088, без ключа; батарея v2 + FC + телеметрия.
cd /root/lab-20261206 || exit 1
pkill -f "venv/bin/ft serve" 2>/dev/null
pkill -f decodrs-server 2>/dev/null
pkill -x llama-server 2>/dev/null
pkill -f "server/app.py" 2>/dev/null
pkill -x rustingstrata 2>/dev/null
sleep 5
export PATH=$HOME/.local/bin:$PATH
export LD_LIBRARY_PATH=/usr/local/cuda-13.5/targets/x86_64-linux/lib:${LD_LIBRARY_PATH:-}
MODEL=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf
setsid rustingstrata serve --model "$MODEL" --gpu --ctx 65536 --mtp 2 --addr 127.0.0.1:8088 \
  --alias qwen4-35b-a3b --no-webui > logs/rustingstrata.log 2>&1 < /dev/null &
MID=""
for i in $(seq 1 600); do
  MID=$(curl -s -m 3 http://127.0.0.1:8088/v1/models | grep -o '"id":"[^"]*"' | head -1 | cut -d'"' -f4)
  [ -n "$MID" ] && break
  sleep 2
done
echo "MODELS_READY MID=$MID after ${i} tries"
ok=0
for i in $(seq 1 20); do
  R2=$(curl -s -m 300 -H "Content-Type: application/json" \
    -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"Ответь одним словом: 2+2=?"}],"max_tokens":16}' \
    http://127.0.0.1:8088/v1/chat/completions)
  echo "$R2" | grep -q '"choices"' && { ok=1; break; }
  sleep 15
done
echo "SMOKE=$ok"; tail -3 logs/rustingstrata.log
[ "$ok" = "1" ] || { echo RUST_DONE; exit 1; }
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-rustingstrata-pass1.csv &
python3 run-battery.py --url http://127.0.0.1:8088/v1 --model qwen4-35b-a3b \
  --tasks tasks-v2.json --out results/lab-20261206-rustingstrata-pass1.jsonl 2>&1 | tail -2
touch /tmp/tele.stop; sleep 2
python3 run-tools.py --url http://127.0.0.1:8088/v1 --model qwen4-35b-a3b --tasks tasks-fc.json --out results/lab-20261206-rustingstrata-fc.jsonl 2>&1 | tail -5
python3 summarize.py results/lab-20261206-rustingstrata-pass1.jsonl
echo RUST_DONE
