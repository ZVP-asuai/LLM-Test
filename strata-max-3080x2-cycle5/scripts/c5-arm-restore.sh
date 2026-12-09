#!/bin/bash
# c5-arm-restore.sh [CONFIGNAME] — CT128 (через pct exec 128): восстановить прод на :8080 с конфигом $R/<CONFIGNAME>
# (по умолчанию config-run.json — исходная сборка). Используется тем же способом, что и restore_prod в chain-cycle5.sh.
CONF=${1:-config-run.json}
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208
UNIT=strata-c2
echo "ARM_RESTORE $CONF $(date +%T)"
[ -f "$R/$CONF" ] || { echo "MISSING CONFIG $R/$CONF"; exit 2; }
kill "$(cat /root/strata-research-20261208/.wd5-ARM 2>/dev/null)" 2>/dev/null
systemctl reset-failed "$UNIT" 2>/dev/null; systemctl stop "$UNIT" 2>/dev/null; sleep 8
systemctl reset-failed strata-restored 2>/dev/null
systemctl stop strata-restored 2>/dev/null
if systemctl start strata-restored 2>/dev/null; then
  if systemctl cat strata-restored 2>/dev/null | grep -q -- "--config $R/$CONF"; then echo RESTART_VIA_START; else
    systemctl stop strata-restored 2>/dev/null; echo RECREATE_OTHER_CONFIG
    systemd-run --unit=strata-restored --collect \
      -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6 \
      -p WorkingDirectory="$C" \
      -p StandardOutput=append:"$R/server.log" -p StandardError=append:"$R/server.log" \
      -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
      "$C/python/bin/python3.12" -m serve.server --engine strata \
      --config "$R/$CONF" \
      --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
      --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens
  fi
else
  echo RECREATING_UNIT
  systemd-run --unit=strata-restored --collect \
    -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6 \
    -p WorkingDirectory="$C" \
    -p StandardOutput=append:"$R/server.log" -p StandardError=append:"$R/server.log" \
    -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
    "$C/python/bin/python3.12" -m serve.server --engine strata \
    --config "$R/$CONF" \
    --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
    --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens
fi
code=000; for i in $(seq 1 24); do code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models || true); [ "$code" = 200 ] && break; sleep 5; done
echo "API_8080=$code $(date +%T)"
systemctl cat strata-restored 2>/dev/null | grep -o -- "--config [^ ]*"
systemctl is-active strata-restored $UNIT 2>&1
ps -eo pid,comm | grep -wE "strata|strata-host"
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader
echo "ARM_RESTORED $(date +%T)"
