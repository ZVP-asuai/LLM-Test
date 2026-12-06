#!/bin/bash
# run-patch-ab.sh — поштучный A/B батареи уровней патч-сюиты llama (l0..l8) на свободном GPU.
# Флаги — как baseline llama UD (MTP sidecar Q8_0, mmproj Q8_0, fa on, fit on), ctx 57344 для
# скорости; env-переключатели патчей включены глобально (до патчей их просто нет в коде).
cd /root/lab-20261206 || exit 1
UD=/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977
MM=/mnt/models-store/Qwen4-variants/ggml-org/Qwen4-35B-A3B-GGUF/mmproj-Qwen4-35B-A3B-Q8_0.gguf
MTP=/mnt/models-store/Qwen4-variants/ggml-org/Qwen4-35B-A3B-GGUF/mtp-Qwen4-35B-A3B-Q8_0.gguf
export LLAMA_QSA_ROWS=1 LLAMA_QSA_ROWS_MAXTOK=100000 LLAMA_QSA_GQA=0 GGML_CUDA_FA_ROWS_MMA_MIN=32
for K in $(seq ${1:-0} ${2:-8}); do
  B=/root/models-dl/llama-patch-builds/l$K
  [ -x "$B/llama-server" ] || { echo "L$K SKIP (no binary)"; continue; }
  pkill -x llama-server 2>/dev/null
  pkill -f "venv/bin/ft serve" 2>/dev/null
  pkill -f decodrs-server 2>/dev/null
  pkill -x rustingstrata 2>/dev/null
  pkill -f "server/app.py" 2>/dev/null
  pkill -f "serve/server.py" 2>/dev/null
  sleep 5
  ( cd "$B" && LD_LIBRARY_PATH="$B" setsid ./llama-server \
      -m "$UD/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf" --mmproj "$MM" \
      --spec-type draft-mtp --spec-draft-model "$MTP" \
      --ctx-size 57344 --parallel 1 --flash-attn on --fit on \
      -ctkd q4_0 -ctvd q4_0 --spec-draft-n-ubatch 16 \
      --alias qwen4-35b-a3b --port 8081 --host 127.0.0.1 \
      > /root/lab-20261206/logs/llapatch-l$K.log 2>&1 & )
  code=0
  for i in $(seq 1 300); do
    code=$(curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:8081/v1/models)
    [ "$code" = "200" ] && break
    sleep 2
  done
  echo "L$K READY=$code after ${i} tries"
  [ "$code" = "200" ] || { echo "L$K SERVE_FAIL"; continue; }
  rm -f /tmp/tele.stop
  TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-llapatch-l$K.csv &
  python3 run-battery.py --url http://127.0.0.1:8081/v1 --model qwen4-35b-a3b \
    --tasks tasks-v2.json --out results/lab-20261206-llapatch-l$K.jsonl 2>&1 | tail -1
  touch /tmp/tele.stop; sleep 2
  echo "L$K BAT_DONE $(date +%H:%M:%S)"
done
pkill -x llama-server 2>/dev/null
echo PATCHAB_DONE
