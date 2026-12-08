#!/bin/bash
# adopt-gp.sh — ADOPTION STRATA_GRAPH_PRIO=1 в продовый конфиг CT128.
# Выполнять ТОЛЬКО если батарея качества stageQ чистая (решение по §10/§12).
# Откат (распечатан в конце): cp config-run.json.pre-gpab-20261208 -> config-run.json + перезапуск юнита.
R=/var/lib/strata-data/strata-restored-20261208
D2=/var/lib/strata-data/strata-research-20261208
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
D=/root/strata-research-20261208
P=/root/qe-lab/prompts
# 1. Остановить quality-инстанс :8083
systemctl stop strata-gpab-q || true
sleep 8
# 2. Бэкап продового конфига + замена (содержимое = конфиг рука B)
cp -f "$R/config-run.json" "$R/config-run.json.pre-gpab-20261208"
python3 -c "import json; c=json.load(open('$D2/config-gp.json')); json.dump(c, open('$R/config-run.json','w'), indent=1)"
chmod 644 "$R/config-run.json"
echo =ADOPT_DIFF=
diff "$R/config-run.json.pre-gpab-20261208" "$R/config-run.json" | head -8
# 3. Перезапуск :8080 с новым конфигом
systemctl stop strata-restored || true
sleep 8
systemd-run --unit=strata-restored --collect \
  -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6 \
  -p WorkingDirectory="$C" \
  -p StandardOutput=append:"$R/server.log" -p StandardError=append:"$R/server.log" \
  -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
  "$C/python/bin/python3.12" -m serve.server --engine strata \
  --config "$R/config-run.json" \
  --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
  --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens
code=000
for i in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models || true)
  [ "$code" = "200" ] && break
  sleep 5
done
echo API_8080=$code
# 4. Верификационные пробы на проде (:8080): warmup + 8K ген-1024 (ожидание decode ~50-75 tok/s)
cd /root/strata-phase2-20261208
python3 parN.py 1 ADOPT-warmup "$P/fill_8k.txt" 64 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8080 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 ADOPT-8k-r1 "$P/fill_8k.txt" 1024 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8080 >> "$D/gp-run-v2.log" 2>&1
nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used --format=csv,noheader > "$D/vram-gp-adopt.txt"
echo =PROCS=
ps -eo pid,comm | grep -w strata | grep -v grep
echo =ENV_PROOF=
GPID=$(ps -eo pid,comm | grep -w strata | grep -v grep | awk '{print $1}' | head -1)
tr "\0" "\n" < /proc/$GPID/environ | grep GRAPH_PRIO > "$D/environ-proof.txt" 2>&1 || echo NO_ENV_MATCH >> "$D/environ-proof.txt"
cat "$D/environ-proof.txt"
echo =FINAL=
tail -2 "$D/gp-probes-v2.jsonl"
echo "=== ADOPT_DONE $(date +%T) ==="
echo "ROLLBACK: cp $R/config-run.json.pre-gpab-20261208 $R/config-run.json; systemctl stop strata-restored; sleep 8; <повторить systemd-run с --config $R/config-run.json --port 8080>"