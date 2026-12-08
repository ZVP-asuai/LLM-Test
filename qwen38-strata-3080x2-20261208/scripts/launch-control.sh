#!/bin/bash
# Запуск восстановленной исторической Strata на 2xRTX3080 (CT128).
# Шаблон — harness GPULAB 04.12 (run_matrix-as-run-*.py): Control 0.1.70 (python -m serve.server)
# + engine rebase-0223 (build/strata, SHA256 b8f63e4d...) + config-run.json.
# ВАЖНО: голый engine-бинарник — протокольный подпроцесс (HELLO/GENERATE/STATS по stdin/stdout);
# при EOF stdin он штатно завершается после READY. HTTP API даёт Control (serve.server).
set -e
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208
mkdir -p "$R"; touch "$R/server.log"; chmod 666 "$R/server.log"
systemd-run --unit=strata-restored --collect \
  -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6 \
  -p WorkingDirectory="$C" \
  -p StandardOutput=append:"$R/server.log" -p StandardError=append:"$R/server.log" \
  -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
  "$C/python/bin/python3.12" -m serve.server --engine strata \
  --config "$R/config-run.json" \
  --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
  --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens
# Остановка: systemctl stop strata-restored
# Готовность: grep "ready:" server.log; API: http://127.0.0.1:8080/v1 (OpenAI-совместимый)