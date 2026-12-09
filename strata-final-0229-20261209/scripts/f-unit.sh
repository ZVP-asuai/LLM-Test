#!/bin/bash
# f-unit.sh — постоянный юнит strata-final.service (CT128): модель грузится при старте (без --lazy), готовность — API
# отвечает И VRAM на обеих картах занята моделью, остановка с достаточным запасом времени, перезапуск при сбое.
# Ключ 1 — файл конфигурации, ключ 2 — TimeoutStopSec (не меньше 60).
set -u
F=/var/lib/strata-data/final-20261209
CFG=${1:-$F/config-final.json}
TSTOP=${2:-180}
[ "$TSTOP" -ge 60 ] || { echo "TimeoutStopSec must be >= 60"; exit 2; }
CWD=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['cwd'])" "$CFG")
if [ "$CWD" = "$F/terminal/0.1.78" ]; then HOMEDIR=$F/home; else HOMEDIR=/opt/strata-0221; fi
cat > /etc/systemd/system/strata-final.service <<EOF
[Unit]
Description=Strata - Qwen3.8 Flash Next UD-Q4_K_XL on 2x RTX 3080 (final config 2026-12-09)
Documentation=file://$F/README.txt
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=strata
Group=strata
WorkingDirectory=$CWD
Environment=HOME=$HOMEDIR
Environment=CUDA_DEVICE_ORDER=PCI_BUS_ID
ExecStart=$CWD/python/bin/python3.12 -m serve.server --engine strata --config $CFG --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer --host 127.0.0.1 --port 8080 --parallel 1 --offline --no-fit-max-tokens
ExecStartPost=/usr/bin/python3 $F/bin/final-ready.py --port 8080 --unit strata-final --gpus 0,1 --min-vram-mib 15000 --timeout 800
TimeoutStartSec=900
TimeoutStopSec=$TSTOP
Restart=on-failure
RestartSec=10
LimitMEMLOCK=infinity
StandardOutput=append:$F/logs/server.log
StandardError=append:$F/logs/server.log

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
cp -a /etc/systemd/system/strata-final.service $F/strata-final.service.copy
echo "unit written: cfg=$CFG cwd=$CWD home=$HOMEDIR TimeoutStopSec=$TSTOP"
