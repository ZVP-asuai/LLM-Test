#!/bin/bash
# c5-armed-host2.sh <TAG:SECS[:NEEDLES]>... — Proxmox HOST. Режим чтения (cpu.stat контейнера CT131) + pct exec 128.
# То же, что c5-armed-host.sh, с двумя отличиями: (1) дожидается, пока в CT128 не будетidle-состояния от предыдущего
# прохода (юнит strata-c2 остановлен, прод на :8080 отвечает, есть c5-log-ARM-* от предыдущего тега), если задан
# PREV=<TAG>; (2) в паре TAG:SECS:NEEDLES после загрузки экземпляра выполняет needle-проверки (stageQ5n.py, напр. 255k)
# до armed-окна. Пример: PREV=BASE c5-armed-host2.sh PIN:180:255k
# Ничего на хосте не меняет.
D=/root/strata-research-20261208
cgu() { awk '/^usage_usec/{print $2}' /sys/fs/cgroup/lxc/131/cpu.stat 2>/dev/null || echo 0; }
echo "ARMED_HOST2_START $(date +%T) args=$* prev=${PREV:-none}"
if [ -n "${PREV:-}" ]; then
  pct exec 128 -- bash -lc "for i in \$(seq 1 200); do if [ -f /$D/c5-log-ARM-$PREV.txt ] && [ \"\$(systemctl is-active strata-c2)\" = inactive ] && [ \"\$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/v1/models)\" = 200 ]; then break; fi; sleep 3; done; echo PREV_DONE \$(date +%T)"
  sleep 40   # grace: предыдущий проход завершает восстановление прода
fi
pct exec 128 -- bash -lc "systemctl stop strata-restored; sleep 8; nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader"
for A in "$@"; do
  TAG=$(echo "$A" | cut -d: -f1); SECS=$(echo "$A" | cut -d: -f2); NDL=$(echo "$A" | cut -d: -f3)
  pct exec 128 -- bash /$D/c5-arm-launch.sh "$TAG" > /tmp/c5-launch-$TAG.out 2>&1; cut -c1-300 /tmp/c5-launch-$TAG.out
  if [ -n "$NDL" ]; then
    pct exec 128 -- bash -lc "python3 $D/stageQ5n.py 8083 $D/c5-q-ARM-$TAG $NDL" 2>&1 | cut -c1-600
    echo "NEEDLES_DONE $TAG $(date +%T)"
  fi
  END=$(( $(date +%s) + SECS )); i=0
  while [ "$(date +%s)" -lt "$END" ]; do
    i=$((i+1)); sleep 12
    if [ $((i % 3)) -eq 0 ]; then K=ARMK; PF=/root/qe-lab/prompts/fill_8k.txt; MT=512
    else K=ARMS; PF=/root/q-strata/q_code_python.txt; MT=384; fi
    STAMP=$(date +%H%M%S); c1=$(cgu); t1=$(date +%s%N)
    out=$(pct exec 128 -- bash -lc "NONCE=0 python3 $D/parC2.py 1 $K-$TAG-$STAMP $PF $MT $D/c5-probes-ARM.jsonl http://127.0.0.1:8083" 2>&1)
    c2=$(cgu); t2=$(date +%s%N)
    load=$(awk -v d=$((c2 - c1)) -v ms=$(( (t2 - t1) / 1000000 )) 'BEGIN{ if (ms<1) ms=1; printf "%d", d*100/(ms*1000) }')
    echo "$(date +%T) $K-$TAG-$STAMP load_during=${load}% $(echo "$out" | grep -o '"agg_decode_correct_tok_s": [0-9.]*' | head -1) err=$(echo "$out" | grep -c -i -E 'error|Traceback|refused')"
  done
  pct exec 128 -- bash /$D/c5-arm-stop.sh "$TAG" > /tmp/c5-stop-$TAG.out 2>&1; cut -c1-300 /tmp/c5-stop-$TAG.out
done
pct exec 128 -- bash /$D/c5-arm-restore.sh > /tmp/c5-restore.out 2>&1; cut -c1-300 /tmp/c5-restore.out
echo "ARMED_HOST2_END $(date +%T)"
