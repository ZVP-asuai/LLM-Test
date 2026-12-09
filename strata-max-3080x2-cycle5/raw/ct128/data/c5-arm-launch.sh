#!/bin/bash
# c5-arm-launch.sh <TAG> — CT128 (запускается с хоста через pct exec 128): свежий экземпляр c2-<TAG>.json на :8083,
# прогретый первым запросом (грузит модель); остаётся работать для armed-проб. Прод не трогает (должен быть остановлен
# вызывающей стороной). Термостат: >=70 C -> остановка экземпляра.
TAG=$1
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208; P=/root/qe-lab/prompts
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
LOGF=$R/server.log; SL=$D/server-c5-ARM.log; UNIT=strata-c2; PORT=8083
echo "ARM_LAUNCH $TAG $(date +%T)"
[ -f "$D2/c2-$TAG.json" ] || { echo "MISSING CONFIG $TAG"; exit 2; }
kill "$(cat $D/.wd5-ARM 2>/dev/null)" 2>/dev/null
systemctl reset-failed $UNIT 2>/dev/null; systemctl stop $UNIT 2>/dev/null; sleep 6
( while :; do t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1)
    echo "$(date +%T) $TAG $t" >> $D/c5-temp-ARM.log
    [ "$t" -ge 70 ] && { echo "THERMAL_STOP $TAG $t" >> $D/c5-temp-ARM.log; systemctl stop $UNIT; break; }
    sleep 2; done ) & echo $! > $D/.wd5-ARM
touch "$SL"; chmod 666 "$SL"
n0=$(wc -l < "$LOGF"); echo $n0 > $D/.n0-ARM-$TAG
systemd-run --unit="$UNIT" --collect -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=1800 -p TimeoutStopSec=6 \
  -p WorkingDirectory="$C" -p StandardOutput=append:"$SL" -p StandardError=append:"$SL" \
  -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
  "$C/python/bin/python3.12" -m serve.server --engine strata --config "$D2/c2-$TAG.json" \
  --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
  --host 127.0.0.1 --port "$PORT" --parallel 1 --lazy --offline --no-fit-max-tokens
echo "SYSTEMD_RUN_RC=$? $(date +%T)"
code=000; for i in $(seq 1 36); do code=$(curl -s -m 5 -o /dev/null -w "%{http_code}" "http://127.0.0.1:$PORT/v1/models" || true); [ "$code" = 200 ] && break; sleep 5; done
echo "API_$PORT=$code $(date +%T)"
[ "$code" = 200 ] || exit 3
NONCE=0 python3 $D/parC2.py 1 "ARM-$TAG-warm" $P/fill_8k.txt 64 $D/c5-probes-ARM.jsonl http://127.0.0.1:$PORT
echo "ARM_READY $TAG $(date +%T)"
