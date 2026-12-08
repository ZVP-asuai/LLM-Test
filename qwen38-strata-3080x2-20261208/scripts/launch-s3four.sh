#!/bin/bash
C=/var/lib/strata-data/ct128-lab-20261204/stage2/ctl/strata-control-0.1.74-linux-x86_64
A=/var/lib/strata-data/s3four-ab-20261208
systemd-run --unit=strata-s3four --collect   -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6   -p WorkingDirectory="$C"   -p StandardOutput=append:"$A/server.log" -p StandardError=append:"$A/server.log"   -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID   "$C/python/bin/python3.12" -m serve.server --engine strata   --config "$A/config-s3four.json"   --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer   --host 127.0.0.1 --port 8081 --parallel 1 --lazy --offline --no-fit-max-tokens
