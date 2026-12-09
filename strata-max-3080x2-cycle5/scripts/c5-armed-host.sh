#!/bin/bash
# c5-armed-host.sh <TAG:SECS>... — Proxmox HOST. Режим чтения (cpu.stat контейнера CT131) + pct exec 128.
# Для каждой пары TAG:SECS: запускает в CT128 экземпляр c2-<TAG>.json, дожидается загрузки, затем SECS секунд
# стреляет пробами в уже загруженный экземпляр (:8083) каждые ~20 с (короткая 384 ток.; каждая третья — 8K/512 ток.),
# подписывая каждую пробу средней нагрузкой CT131 за время пробы. В конце восстанавливает прод.
# Ничего на хосте не меняет. Пример: c5-armed-host.sh PIN:240 BASE:180
D=/root/strata-research-20261208
cgu() { awk '/^usage_usec/{print $2}' /sys/fs/cgroup/lxc/131/cpu.stat 2>/dev/null || echo 0; }
echo "ARMED_HOST_START $(date +%T) args=$* wait_chain=${WAITRD:-none}"
# дождаться конца предыдущей цепочки (метка CHAIN_DONE), чтобы два тестовых экземпляра не пересеклись
if [ -n "${WAITRD:-}" ]; then
  pct exec 128 -- bash -lc "for i in \$(seq 1 150); do grep -aq '=== CHAIN_DONE $WAITRD' /$D/chain-$WAITRD.console && break; sleep 3; done; echo WAIT_CHAIN_DONE \$(date +%T)"
fi
pct exec 128 -- bash -lc "systemctl stop strata-restored; sleep 8; nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader"
for A in "$@"; do
  TAG=${A%%:*}; SECS=${A##*:}
  pct exec 128 -- bash /$D/c5-arm-launch.sh "$TAG" 2>&1 | cut -c1-300
  END=$(( $(date +%s) + SECS )); i=0
  while [ "$(date +%s)" -lt "$END" ]; do
    i=$((i+1)); sleep 12
    if [ $((i % 3)) -eq 0 ]; then K=ARMK; PF=/root/qe-lab/prompts/fill_8k.txt; MT=512
    else K=ARMS; PF=/root/q-strata/q_code_python.txt; MT=384; fi
    STAMP=$(date +%H%M%S); c1=$(cgu); t1=$(date +%s%N)
    out=$(pct exec 128 -- bash -lc "NONCE=0 python3 $D/parC2.py 1 $K-$TAG-$STAMP $PF $MT $D/c5-probes-ARM.jsonl http://127.0.0.1:8083" 2>&1)
    c2=$(cgu); t2=$(date +%s%N)
    load=$(awk -v d=$((c2 - c1)) -v ms=$(( (t2 - t1) / 1000000 )) 'BEGIN{ if (ms<1) ms=1; printf "%d", d*100/(ms*1000) }')
    echo "$(date +%T) $K-$TAG-$STAMP load_during=${load}% $(echo "$out" | grep -o '"agg_decode_correct_tok_s": [0-9.]*' | head -1) $(echo "$out" | grep -c -i -E 'error|Traceback')"
  done
  pct exec 128 -- bash /$D/c5-arm-stop.sh "$TAG" 2>&1 | cut -c1-300
done
pct exec 128 -- bash /$D/c5-arm-restore.sh 2>&1 | cut -c1-300
echo "ARMED_HOST_END $(date +%T)"
