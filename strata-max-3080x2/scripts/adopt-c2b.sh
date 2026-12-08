#!/bin/bash
# adopt-c2b.sh — (WORKERS=16 дополнительно меняет --pool-workers). Исходная идея: принятие --aux-cpus auto в прод-конфиг CT128 (с резервной копией), запуск :8080,
# доказательство (cmdline движка + строка лога), качество stageQ2 (клон stageQ на :8080), контрольные пробы.
R=/var/lib/strata-data/strata-restored-20261208
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
D=/root/strata-research-20261208; P=/root/qe-lab/prompts
OUT=$D/c2-adopt.jsonl
echo "=== ADOPT_C2_START $(date +%T)"
systemctl stop strata-c2 2>/dev/null; systemctl stop strata-restored 2>/dev/null; sleep 8
if [ ! -f "$R/config-run.json.pre-c2-20261208" ]; then cp -p "$R/config-run.json" "$R/config-run.json.pre-c2-20261208" && echo BACKUP_OK; else echo BACKUP_EXISTS; fi
python3 - <<'PY'
import json, os
WORKERS=os.environ.get("WORKERS")
p='/var/lib/strata-data/strata-restored-20261208/config-run.json'
c=json.load(open(p)); a=c['args']; i=a.index('--aux-cpus')
assert a[i+1]=='23', a[i+1]
a[i+1]='auto'
if WORKERS:
    j=a.index('--pool-workers'); a[j+1]=WORKERS
json.dump(c,open(p,'w'),indent=1)
print('CONFIG_WRITTEN')
PY
chown strata:strata "$R/config-run.json"; chmod 644 "$R/config-run.json"
echo =DIFF=; diff "$R/config-run.json.pre-c2-20261208" "$R/config-run.json"
N0=$(wc -l < "$R/server.log")
if ! systemd-run --unit=strata-restored --collect \
  -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6 \
  -p WorkingDirectory="$C" \
  -p StandardOutput=append:"$R/server.log" -p StandardError=append:"$R/server.log" \
  -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
  "$C/python/bin/python3.12" -m serve.server --engine strata \
  --config "$R/config-run.json" \
  --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
  --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens 2>/dev/null; then
  echo "SYSTEMD_RUN_FAILED (unit still loaded) -> systemctl start strata-restored"; systemctl start strata-restored
fi
code=000; for i in $(seq 1 24); do code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models || true); [ "$code" = "200" ] && break; sleep 5; done
echo "API_8080=$code"
cd /root/strata-phase2-20261208
python3 parN.py 1 ADOPT2-warmup "$P/fill_8k.txt" 64 "$OUT" http://127.0.0.1:8080 >> "$D/c2-adopt-console.log" 2>&1
echo =PROOF=; PIDX=$(pgrep -x strata-host | head -1); echo "pid=$PIDX"; tr '\0' ' ' < /proc/$PIDX/cmdline | grep -o -- "--aux-cpus [a-z0-9,]*"
tail -n +$N0 "$R/server.log" | grep -iE "aux cpus|pool workers on|resident experts|free with everything" | cut -c1-300
echo =THREADS=; for t in /proc/$PIDX/task/*; do printf "%s|%s\n" "$(cat $t/comm)" "$(taskset -p $(basename $t) 2>/dev/null | awk '{print $NF}')"; done | sort | uniq -c | sort -rn | head -24
python3 "$D/stageQ2.py" > "$D/stageq2-console.log" 2>&1; echo "STAGEQ2_RC=$?"
grep -E "STAGE_Q_DONE|\"ok\": false|FAIL|HARNESS|RECHECK" "$D/stageq2-console.log" | cut -c1-260 | tail -n 14
for r in 1 2 3; do python3 parN.py 1 "ADOPT2-8k-r$r" "$P/fill_8k.txt" 512 "$OUT" http://127.0.0.1:8080 >> "$D/c2-adopt-console.log" 2>&1; done
python3 parN.py 1 ADOPT2-128k-r1 "$P/fill_128k.txt" 256 "$OUT" http://127.0.0.1:8080 >> "$D/c2-adopt-console.log" 2>&1
echo =PROBES=; grep '"summary"' "$OUT" | sed -E 's/.*"tag": "([^"]*)".*"agg_decode_correct_tok_s": ([0-9.]+).*"ttfts_s": \[([^]]*)\].*"finishes": \[([^]]*)\].*/\1 decode=\2 ttft=\3 finish=\4/'
nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used --format=csv,noheader
echo =UNITS=; systemctl is-active strata-restored strata-c2 2>&1; ps -eo pid,comm | grep -w strata | grep -v grep
echo "=== ADOPT_C2_DONE $(date +%T) ==="
echo "ROLLBACK: cp /var/lib/strata-data/strata-restored-20261208/config-run.json.pre-c2-20261208 /var/lib/strata-data/strata-restored-20261208/config-run.json; systemctl stop strata-restored; <systemd-run ... --config config-run.json --port 8080 (см. restore_prod в chain-cycle2.sh)>"
