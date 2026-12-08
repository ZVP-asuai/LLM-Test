#!/bin/bash
# d3-kvq4.sh — D3: KV q4_0 A/B (отдельный инстанс :8082), затем восстановление оригинала :8080.
# Правило эксперимента: config-kvq4.json отличается от config-run.json РОВНО одной строкой
# (--kv int8 -> q4_0); diff проверен; бэкап config-run.json.orig-backup создан.
# Измерения: warmup + 8K x2 + 32K x2 (gen 512 — как в Stage B baseline), VRAM,
# пункт качества (ru grammar, 1024), стабильность (unit active, ошибок в логе нет).
# После: stop kvq4, start/recreate restored, API 200 + рабочий probe.
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208
P=/root/qe-lab/prompts
D=/root/strata-phase2-20261208/d3
mkdir -p "$D"; touch "$D/server-kvq4.log"; chmod 666 "$D/server-kvq4.log"
echo "=== D3_START $(date +%T) ==="
# 1. Остановить оригинал :8080 (освободить VRAM для второго инстанса)
systemctl stop strata-restored || true
sleep 8
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader > "$D/vram-after-stop.txt"
# 2. Запустить KV q4_0 инстанс на :8082 (ровно один параметр изменён)
systemd-run --unit=strata-kvq4 --collect \
  -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=3600 -p TimeoutStopSec=6 \
  -p WorkingDirectory="$C" \
  -p StandardOutput=append:"$D/server-kvq4.log" -p StandardError=append:"$D/server-kvq4.log" \
  -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
  "$C/python/bin/python3.12" -m serve.server --engine strata \
  --config "$R/config-kvq4.json" \
  --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
  --host 127.0.0.1 --port 8082 --parallel 1 --lazy --offline --no-fit-max-tokens
# 3. Ждать готовности API (lazy: ready сразу, загрузка модели — на первом запросе ~110 с)
code=000
for i in $(seq 1 24); do
  code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8082/v1/models || true)
  [ "$code" = "200" ] && break
  sleep 5
done
echo "API_8082=$code"
# 4. Warmup (загрузка модели) + A/B пробы 8K/32K (gen 512)
cd /root/strata-phase2-20261208
python3 parN.py 1 D3-warmup "$P/fill_8k.txt" 64 "$D/p-warmup.jsonl" http://127.0.0.1:8082 >> "$D/run.log" 2>&1
python3 parN.py 1 D3-8k-r1 "$P/fill_8k.txt" 512 "$D/p-8k-r1.jsonl" http://127.0.0.1:8082 >> "$D/run.log" 2>&1
python3 parN.py 1 D3-8k-r2 "$P/fill_8k.txt" 512 "$D/p-8k-r2.jsonl" http://127.0.0.1:8082 >> "$D/run.log" 2>&1
python3 parN.py 1 D3-32k-r1 "$P/fill_32k.txt" 512 "$D/p-32k-r1.jsonl" http://127.0.0.1:8082 >> "$D/run.log" 2>&1
python3 parN.py 1 D3-32k-r2 "$P/fill_32k.txt" 512 "$D/p-32k-r2.jsonl" http://127.0.0.1:8082 >> "$D/run.log" 2>&1
nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used --format=csv,noheader > "$D/vram-d3.txt"
# 5. Пункт качества (ru grammar, 1024) на q4_0
python3 kvq.py http://127.0.0.1:8082 > "$D/ru-q4.json" 2>&1
# 6. Остановить q4_0 инстанс, восстановить оригинал :8080
systemctl stop strata-kvq4 || true
sleep 8
if systemctl start strata-restored 2>/dev/null; then
  echo RESTART_VIA_START
else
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
# 7. Проверки восстановления: API 200 + рабочий probe + нет лишних процессов
code=000
for i in $(seq 1 24); do
  code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models || true)
  [ "$code" = "200" ] && break
  sleep 5
done
echo "API_8080=$code"
python3 parN.py 1 RESTORE-warmup "$P/fill_8k.txt" 64 "$D/p-restore.jsonl" http://127.0.0.1:8080 >> "$D/run.log" 2>&1
nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used --format=csv,noheader > "$D/vram-final.txt"
echo =PROCS=
ps -eo pid,comm | grep -w strata | grep -v grep
echo =UNITS=
systemctl is-active strata-restored strata-kvq4 2>&1
echo =KVQ4_LOG_PROOF=
grep -iE "q4_0|kv mode|KV streaming" "$D/server-kvq4.log" | head -5
echo =KVQ4_ERRORS=
grep -icE "error|fail|oom" "$D/server-kvq4.log" || true
echo "=== D3_RESTORE_DONE $(date +%T) ==="