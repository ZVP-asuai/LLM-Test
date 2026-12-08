#!/bin/bash
# chain-cycle4b.sh <ROUND> <TAG>...  — цикл 4, вторая серия. То же, что chain-cycle4.sh, с двумя отличиями:
#  * каталог Control берётся из ключа cwd конфига варианта (тег C77 = официальный Control 0.1.77);
#  * длинные промпты по файлам-меткам рядом с конфигом: c2-<TAG>.no128 убирает 128K, c2-<TAG>.long255 добавляет 255K (256 tok).
RD=$1; shift
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208
P=/root/qe-lab/prompts; Q=/root/q-strata
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
LOGF=$R/server.log
OUT=$D/c4-probes-$RD.jsonl; LOG=$D/c4-run-$RD.log; TL=$D/c4-temp-$RD.log; SL=$D/server-c2-$RD.log
PORT=8083; UNIT=strata-c2
DEADLINE_TIME=${DEADLINE_TIME:-00:59:00}
DEAD=$(date -d "today $DEADLINE_TIME" +%s)
mkdir -p "$D" "$D2"; touch "$SL" "$LOG" "$TL"; chmod 666 "$SL"; chmod 755 "$D2"
echo "=== CHAIN_START $RD $(date +%T) tags: $* deadline=$DEADLINE_TIME"

# 1. Конфиги: прод + ровно одно изменение; BASEn — копии BASE; во все — STRATA_DIAG_POOL=1
python3 - "$@" <<'PY'
import json, copy, os, sys
R='/var/lib/strata-data/strata-restored-20261208/config-run.json'; D2='/var/lib/strata-data/strata-research-20261208'
tags=sys.argv[1:]
c=json.load(open(R))
def setv(a,k,v): a[a.index(k)+1]=v
def drop(a,k,n=1):
    i=a.index(k); del a[i:i+1+n]
def save(n,f):
    x=copy.deepcopy(c); f(x); json.dump(x,open(f'{D2}/c2-{n}.json','w'),indent=1)
save('BASE',lambda x:None)
b=open(f'{D2}/c2-BASE.json').read()
for t in tags:
    if t.startswith('BASE') and t!='BASE' and not os.path.exists(f'{D2}/c2-{t}.json'): open(f'{D2}/c2-{t}.json','w').write(b)
    p=f'{D2}/c2-{t}.json'
    if not os.path.exists(p): print('MISSING CONFIG', t); continue
    x=json.load(open(p)); x['env']['STRATA_DIAG_POOL']='1'; json.dump(x,open(p,'w'),indent=1)
PY
chmod 644 "$D2"/c2-*.json
echo =CFG_DIFF_BASE=
for t in "$@"; do echo "-- $t: $(diff "$D2/c2-BASE.json" "$D2/c2-$t.json" | grep '^[<>]' | grep -v DIAG_POOL | tr -s ' ' | cut -c1-500)"; done

threads() { PIDX=$(pgrep -x strata-host | head -1); echo "pid=$PIDX"
  for t in /proc/$PIDX/task/*; do printf "%s|%s\n" "$(cat $t/comm)" "$(taskset -p $(basename $t) 2>/dev/null | awk '{print $NF}')"; done | sort | uniq -c | sort -rn | head -45; }

watch() { ( while :; do t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1)
    echo "$(date +%T) $1 $t" >> "$TL"
    if [ "$t" -ge 70 ]; then echo "THERMAL_STOP $1 $t" >> "$TL"; systemctl stop $UNIT; break; fi; sleep 2; done ) & echo $! > "$D/.wd-$RD"; }
unwatch() { kill "$(cat "$D/.wd-$RD" 2>/dev/null)" 2>/dev/null; }

launch_arm() {
  CFG="$1"
  CDIR=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('cwd') or '$C')" "$CFG")   # каталог Control из конфига
  echo "CONTROL_DIR=$CDIR"
  systemd-run --unit="$UNIT" --collect \
    -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=900 -p TimeoutStopSec=6 \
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
battery() { # $1 = префикс метки
  mprobe "$1-warm" $P/fill_8k.txt 64 || return 1
  for r in 1 2 3 4; do mprobe "$1-s$r" $Q/q_code_python.txt 384 || return 1; done
  for r in 1 2 3; do mprobe "$1-8k-r$r" $P/fill_8k.txt 512 || return 1; done
  [ -f "$D2/c2-$2.no128" ] || { mprobe "$1-128k-r1" $P/fill_128k.txt 256 || return 1; }        # 128K, пока нет файла-метки .no128
  [ -f "$D2/c2-$2.long255" ] && { mprobe "$1-255k-r1" $P/fill_255k.txt 256 || return 1; }     # 255K только по метке .long255
  return 0
}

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

# 2. Остановить прод
systemctl reset-failed "$UNIT" 2>/dev/null; systemctl stop "$UNIT" 2>/dev/null
systemctl stop strata-restored || true; sleep 8
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader

# 3. Варианты по очереди (каждый — свежий экземпляр)
for T in "$@"; do
  TAG=$RD-$T
  systemctl stop $UNIT 2>/dev/null; sleep 6
  [ "$(date +%s)" -gt "$DEAD" ] && { echo "DEADLINE_STOP before $TAG $(date +%T)"; break; }
  n0=$(wc -l < "$LOGF")
  watch "$T"
  launch_arm "$D2/c2-$T.json"
  battery "$TAG" "$T"; rc=$?
  unwatch
  sleep 2
  nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used,pcie.link.gen.current --format=csv,noheader > "$D/c4-vram-$TAG.txt"
  tail -n +$((n0+1)) "$LOGF" | grep -aE "PCIe share|diag-pool|generated in|CPU workers|pool workers|aux|resident|free with|drafter|MTP|DFlash|drafts|accepted|declined|out of memory|error|prompt chunk|unrecognized|unknown option|Traceback" | cut -c1-420 > "$D/c4-log-$TAG.txt"
  echo "--- $TAG rc=$rc $(date +%T) temp_max=$(awk -v u="$T" '$2==u{if($3>m)m=$3} END{print m}' "$TL")"
  grep -a "PCIe share" "$D/c4-log-$TAG.txt" | tail -n 4 | cut -c1-210
  grep -a "diag-pool" "$D/c4-log-$TAG.txt" | tail -n 2 | cut -c1-440
  grep -aE "CPU workers|pool workers|aux|drafter|MTP|DFlash|resident|free with|prompt chunk|accepted|unrecognized|unknown option|Traceback|rror" "$D/c4-log-$TAG.txt" | sort -u | head -8 | cut -c1-330
  echo "--- threads"; threads | head -24
  echo "=== ${TAG}_DONE $(date +%T)"
done

# 4. Остановить тест, восстановить прод
systemctl stop $UNIT 2>/dev/null; sleep 8
restore_prod
echo "=PROCS="; ps -eo pid,comm | grep -w strata | grep -v grep
echo "=UNITS="; systemctl is-active strata-restored $UNIT 2>&1
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader
echo "=TABLES="
for T in "$@"; do python3 $D/table-c2.py "$OUT" "$RD-$T"; done
echo "=== CHAIN_DONE $RD $(date +%T) ==="
