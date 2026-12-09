#!/bin/bash
# chain-cycle5.sh <ROUND> <MODE> <TAG>...  — цикл 5. Каждый TAG — свежий экземпляр из $D2/c2-<TAG>.json на :8083.
#   MODE=q: батарея качества stageQ5 (6 текстовых, vision, FC, needle 64K/192K/255K; первый запрос грузит модель),
#           затем короткая батарея скорости (короткие x4, 8K x3);
#   MODE=p: батарея скорости (warm 8K — первый запрос грузит модель, короткие x4, 8K x3);
#           128K / 255K — по меткам c2-<TAG>.long128 / c2-<TAG>.long255.
# Прод (:8080) на время цепочки остановлен и в конце восстановлен. Температурный предел 70 C.
RD=$1; MODE=$2; shift 2
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208
P=/root/qe-lab/prompts; Q=/root/q-strata
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
LOGF=$R/server.log
OUT=$D/c5-probes-$RD.jsonl; LOG=$D/c5-run-$RD.log; TL=$D/c5-temp-$RD.log; SL=$D/server-c5-$RD.log
PORT=8083; UNIT=strata-c2
DEADLINE_TIME=${DEADLINE_TIME:-08:12:00}
DEAD=$(date -d "today $DEADLINE_TIME" +%s)
mkdir -p "$D"; touch "$SL" "$LOG" "$TL"; chmod 666 "$SL"
echo "=== CHAIN_START $RD $(date +%T) mode=$MODE tags: $* deadline=$DEADLINE_TIME"
for T in "$@"; do p="$D2/c2-$T.json"; [ -f "$p" ] || { echo "MISSING CONFIG $T"; exit 2; }; echo "-- $T: $(diff "$D2/c2-BASE.json" "$p" | grep '^[<>]' | tr -s ' ' | cut -c1-400)"; done

threads() { PIDX=$(pgrep -x strata-host | head -1)
  for t in /proc/$PIDX/task/*; do printf "%s|%s\n" "$(cat $t/comm)" "$(taskset -p $(basename $t) 2>/dev/null | awk '{print $NF}')"; done | sort | uniq -c | sort -rn | head -20; }
watch() { ( while :; do t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1)
    echo "$(date +%T) $1 $t" >> "$TL"
    if [ "$t" -ge 70 ]; then echo "THERMAL_STOP $1 $t" >> "$TL"; systemctl stop $UNIT; break; fi; sleep 2; done ) & echo $! > "$D/.wd5-$RD"; }
unwatch() { kill "$(cat "$D/.wd5-$RD" 2>/dev/null)" 2>/dev/null; }
launch_arm() {
  CFG="$1"
  CDIR=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('cwd') or '$C')" "$CFG")
  echo "CONTROL_DIR=$CDIR"
  systemd-run --unit="$UNIT" --collect \
    -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=1800 -p TimeoutStopSec=6 \
    -p WorkingDirectory="$CDIR" \
    -p StandardOutput=append:"$SL" -p StandardError=append:"$SL" \
    -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
    "$CDIR/python/bin/python3.12" -m serve.server --engine strata \
    --config "$CFG" \
    --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
    --host 127.0.0.1 --port "$PORT" --parallel 1 --lazy --offline --no-fit-max-tokens
  code=000
  for i in $(seq 1 36); do code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:$PORT/v1/models" || true); [ "$code" = "200" ] && break; sleep 5; done
  echo "API_$PORT=$code $(date +%T)"
}
mprobe() { [ "$(date +%s)" -gt "$DEAD" ] && { echo "DEADLINE_SKIP $1" >> "$LOG"; return 1; }
  NONCE=0 python3 $D/parC2.py 1 "$1" "$2" "$3" "$OUT" "http://127.0.0.1:$PORT" >> "$LOG" 2>&1; }
perf() { mprobe "$1-warm" $P/fill_8k.txt 64 || return 1
  for r in 1 2 3 4; do mprobe "$1-s$r" $Q/q_code_python.txt 384 || return 1; done
  for r in 1 2 3; do mprobe "$1-8k-r$r" $P/fill_8k.txt 512 || return 1; done
  [ -f "$D2/c2-$2.long128" ] && { mprobe "$1-128k-r1" $P/fill_128k.txt 256 || return 1; }
  [ -f "$D2/c2-$2.long255" ] && { mprobe "$1-255k-r1" $P/fill_255k.txt 256 || return 1; }
  return 0; }
restore_prod() {
  systemctl reset-failed "$UNIT" 2>/dev/null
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
  code=000; for i in $(seq 1 24); do code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models || true); [ "$code" = "200" ] && break; sleep 5; done
  echo "API_8080=$code"
}

systemctl reset-failed "$UNIT" 2>/dev/null; systemctl stop "$UNIT" 2>/dev/null
systemctl stop strata-restored || true; sleep 8
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader

for T in "$@"; do
  TAG=$RD-$T
  systemctl stop $UNIT 2>/dev/null; sleep 6
  [ "$(date +%s)" -gt "$DEAD" ] && { echo "DEADLINE_STOP before $TAG $(date +%T)"; break; }
  n0=$(wc -l < "$LOGF")
  watch "$T"
  launch_arm "$D2/c2-$T.json"
  if [ "$MODE" = q ]; then
    [ "$(date +%s)" -le "$DEAD" ] && { python3 $D/stageQ5.py $PORT "$D/c5-q-$TAG" > "$D/c5-q-$TAG.console" 2>&1; echo "STAGEQ5_RC=$? $(date +%T)"; }
  fi
  perf "$TAG" "$T"; rc=$?
  unwatch
  sleep 2
  nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used,pcie.link.gen.current --format=csv,noheader > "$D/c5-vram-$TAG.txt"
  tail -n +$((n0+1)) "$LOGF" | grep -aE "PCIe share|diag-pool|generated in|CPU workers|pool workers|aux|resident|free with|drafter|MTP|DFlash|drafts|accepted|declined|out of memory|error|prompt chunk|unrecognized|unknown option|Traceback" | cut -c1-420 > "$D/c5-log-$TAG.txt"
  echo "--- $TAG rc=$rc $(date +%T) temp_max=$(awk -v u="$T" '$2==u{if($3>m)m=$3} END{print m}' "$TL")"
  grep -a "PCIe share" "$D/c5-log-$TAG.txt" | tail -n 3 | cut -c1-210
  grep -a "diag-pool" "$D/c5-log-$TAG.txt" | tail -n 1 | cut -c1-440
  grep -aE "pool workers on logical|aux cpus|unrecognized|unknown option|Traceback|out of memory" "$D/c5-log-$TAG.txt" | sort -u | head -4 | cut -c1-300
  echo "=== ${TAG}_DONE $(date +%T)"
done

systemctl stop $UNIT 2>/dev/null; sleep 8
restore_prod
echo "=PROCS="; ps -eo pid,comm | grep -w strata | grep -v grep
echo "=UNITS="; systemctl is-active strata-restored $UNIT 2>&1
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader
echo "=TABLES="
for T in "$@"; do python3 $D/table-c2.py "$OUT" "$RD-$T"; done
echo "=== CHAIN_DONE $RD $(date +%T) ==="
