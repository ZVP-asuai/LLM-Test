#!/bin/bash
# exp-gp-ab-v2.sh — A/B: STRATA_GRAPH_PRIO=1 против исходной конфигурации (v2).
# Исправление v1: конфиги сервера (User=strata) должны лежать ВНЕ /root (700) —
# перенесены в /var/lib/strata-data/strata-research-20261208 (паттерн D3, проверенный путь).
# Артефакты v2 — с суффиксом -v2 (v1 сохранён как есть, не удалялся).
# Рука A = config-gp-base.json (копия оригинала); рука B = + ровно одна env STRATA_GRAPH_PRIO=1.
# Пробы: warmup + 8K x3 (ген 1024) + 128K x1 (ген 384) на руку; после — восстановление :8080.
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208
P=/root/qe-lab/prompts
D=/root/strata-research-20261208
D2=/var/lib/strata-data/strata-research-20261208
mkdir -p "$D" "$D2"; touch "$D/server-gp-v2.log"; chmod 666 "$D/server-gp-v2.log"
echo "=== GP_AB_V2_START $(date +%T) ==="
# 1. Конфиги обеих рук в strata-читаемом каталоге
python3 -c "import json; c=json.load(open('$R/config-run.json')); json.dump(c, open('$D2/config-gp-base.json','w'), indent=1)"
python3 -c "import json; c=json.load(open('$R/config-run.json')); c['env']['STRATA_GRAPH_PRIO']='1'; json.dump(c, open('$D2/config-gp.json','w'), indent=1)"
chmod 644 "$D2"/*.json
cp "$R/config-run.json" "$D/config-run-snapshot-v2.json"
echo =CONFIG_DIFF=
diff "$D2/config-gp-base.json" "$D2/config-gp.json" | head -8
echo =READ_CHECK=
su strata -s /bin/bash -c "head -c 40 $D2/config-gp-base.json" && echo READ_OK || echo READ_FAIL
# 2. Подчистить Failed-состояния v1 и остановить оригинал :8080 (освободить VRAM)
systemctl reset-failed 'strata-gpab-*' 2>/dev/null || true
systemctl stop strata-restored || true
sleep 8
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader > "$D/vram-gp-after-stop-v2.txt"
launch_arm() {
  CFG="$1"; UNIT="$2"; PORT="$3"
  systemd-run --unit="$UNIT" --collect \
    -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=3600 -p TimeoutStopSec=6 \
    -p WorkingDirectory="$C" \
    -p StandardOutput=append:"$D/server-gp-v2.log" -p StandardError=append:"$D/server-gp-v2.log" \
    -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
    "$C/python/bin/python3.12" -m serve.server --engine strata \
    --config "$CFG" \
    --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
    --host 127.0.0.1 --port "$PORT" --parallel 1 --lazy --offline --no-fit-max-tokens
  code=000
  for i in $(seq 1 36); do
    code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:$PORT/v1/models" || true)
    [ "$code" = "200" ] && break
    sleep 5
  done
  echo "API_$PORT=$code ($UNIT)"
}
cd /root/strata-phase2-20261208
# 3. Рука A (baseline без GRAPH_PRIO)
systemctl stop strata-gpab-a strata-gpab-b 2>/dev/null || true
sleep 3
launch_arm "$D2/config-gp-base.json" strata-gpab-a 8083
python3 parN.py 1 GPA-warmup "$P/fill_8k.txt" 64 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 GPA-8k-r1 "$P/fill_8k.txt" 1024 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 GPA-8k-r2 "$P/fill_8k.txt" 1024 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 GPA-8k-r3 "$P/fill_8k.txt" 1024 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 GPA-128k-r1 "$P/fill_128k.txt" 384 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used --format=csv,noheader > "$D/vram-gp-a-v2.txt"
echo "=== ARM_A_DONE $(date +%T) ==="
# 4. Рука B (STRATA_GRAPH_PRIO=1)
systemctl stop strata-gpab-a || true
sleep 8
launch_arm "$D2/config-gp.json" strata-gpab-b 8083
GPID=$(ps -eo pid,comm | grep -w strata | grep -v grep | awk '{print $1}' | head -1)
echo =GP_ENV_PROOF=
tr "\0" "\n" < /proc/$GPID/environ | grep -c GRAPH_PRIO || true
python3 parN.py 1 GPB-warmup "$P/fill_8k.txt" 64 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 GPB-8k-r1 "$P/fill_8k.txt" 1024 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 GPB-8k-r2 "$P/fill_8k.txt" 1024 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 GPB-8k-r3 "$P/fill_8k.txt" 1024 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
python3 parN.py 1 GPB-128k-r1 "$P/fill_128k.txt" 384 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8083 >> "$D/gp-run-v2.log" 2>&1
nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used --format=csv,noheader > "$D/vram-gp-b-v2.txt"
echo "=== ARM_B_DONE $(date +%T) ==="
grep -inE "graph prio|priority|GRAPH_PRIO" "$D/server-gp-v2.log" | head -4
# 5. Восстановить оригинал :8080
systemctl stop strata-gpab-b || true
sleep 8
if systemctl start strata-restored 2>/dev/null; then echo RESTART_VIA_START; else
  echo RECREATING_UNIT
  systemd-run --unit=strata-restored --collect \
    -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6 \
    -p WorkingDirectory="$C" \
    -p StandardOutput=append:"$R/server.log" -p StandardError=append:"$R/server.log" \
    -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
    "$C/python/bin/python3.12" -m serve.server --engine strata \
    --config "$R/config-run.json" \
    --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
    --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens
fi
code=000
for i in $(seq 1 24); do
  code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models || true)
  [ "$code" = "200" ] && break
  sleep 5
done
echo "API_8080=$code"
python3 parN.py 1 RESTORE2-warmup "$P/fill_8k.txt" 64 "$D/gp-probes-v2.jsonl" http://127.0.0.1:8080 >> "$D/gp-run-v2.log" 2>&1
nvidia-smi --query-gpu=index,temperature.gpu,memory.used --format=csv,noheader > "$D/vram-gp-final-v2.txt"
echo =PROCS=
ps -eo pid,comm | grep -w strata | grep -v grep
echo =UNITS=
systemctl is-active strata-restored strata-gpab-a strata-gpab-b 2>&1
echo "=== GP_AB_V2_RESTORE_DONE $(date +%T) ==="