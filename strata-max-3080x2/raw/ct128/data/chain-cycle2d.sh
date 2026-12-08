#!/bin/bash
# chain-cycle2.sh — цикл 2: последовательный прогон вариантов конфигурации на :8083 (по одному экземпляру в VRAM).
# usage: chain-cycle2.sh <ROUND> <VARIANT>...   варианты: BASE AUX MTP PREF AUXPRE MTPB
# В начале останавливает прод :8080, в конце восстанавливает его (lazy: API 200, модель грузится по первому запросу).
# Тепловой предохранитель: >=70 C на любой GPU -> systemctl stop strata-c2 (причина пишется в temp-лог).
# Дедлайн: после DEADLINE_TIME пробы не запускаются (DEADLINE_SKIP), экземпляр останавливается, прод восстанавливается.
RD=$1; shift
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
R=/var/lib/strata-data/strata-restored-20261208
P=/root/qe-lab/prompts; Q=/root/q-strata
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
OUT=$D/c2-probes-$RD.jsonl; LOG=$D/c2-run-$RD.log; TL=$D/c2-temp-$RD.log; SL=$D/server-c2-$RD.log
PORT=8083; UNIT=strata-c2
DEADLINE_TIME=${DEADLINE_TIME:-22:40:00}
DEAD=$(date -d "today $DEADLINE_TIME" +%s)
mkdir -p "$D" "$D2"; touch "$SL" "$LOG" "$TL"; chmod 666 "$SL"; chmod 755 "$D2"
echo "=== CHAIN_START $RD $(date +%T) variants: $* deadline=$DEADLINE_TIME"

# 1. Конфиги вариантов (strata-читаемый каталог; каждый = прод + ровно одно изменение)
python3 - <<'PY'
import json, copy
R='/var/lib/strata-data/strata-restored-20261208/config-run.json'; D2='/var/lib/strata-data/strata-research-20261208'
c=json.load(open(R))
def setv(a,k,v): a[a.index(k)+1]=v
def drop(a,k,n=1):
    i=a.index(k); del a[i:i+1+n]
def save(n,f):
    x=copy.deepcopy(c); f(x); json.dump(x,open(f'{D2}/c2-{n}.json','w'),indent=1)
save('BASE',lambda x:None)
def aux(x): setv(x['args'],'--aux-cpus','auto')
def pref(x): setv(x['args'],'--prefill','auto:16384')
def mtp(x):
    setv(x['args'],'--draft','mtp')
    for k,n in (('--draft-fallback',1),('--draft-model',1),('--draft-cap',1),('--draft-conf',1)): drop(x['args'],k,n)
def both(x): aux(x); pref(x)
def mtpb(x):
    mtp(x); x['env']['STRATA_SPLIT_MTP_BATCH']='1'
def mtp2(x):
    x['drafting']='mtp'                 # Control собирает аргументы драфтера из ключа drafting, а не из args
    for lst in (x['args'], x['user_args']):
        for k,n in (('--draft-cap',1),('--draft-model',1),('--draft-conf',1),('--draft-fallback',1)):
            if k in lst:
                i=lst.index(k); del lst[i:i+1+n]
        if '--spec' in lst: lst[lst.index('--spec')+1]='4'      # официальное окно MTP по умолчанию (MTP 4)
        if '--draft' in lst: lst[lst.index('--draft')+1]='mtp'
def auxw16(x):
    aux(x); setv(x['args'],'--pool-workers','16')    # на 2 воркера меньше: ядра 60,61 освобождаются для aux-потоков
for n,f in (('AUX',aux),('PREF',pref),('MTP',mtp),('AUXPRE',both),('MTPB',mtpb),('MTP2',mtp2),('AUXW16',auxw16)): save(n,f)
PY
chmod 644 "$D2"/c2-*.json
cp -f "$R/config-run.json" "$D/c2-config-run-snapshot.json"
echo =CFG_DIFF_BASE=
for v in "$@"; do echo "-- $v: $(diff "$D2/c2-BASE.json" "$D2/c2-$v.json" | grep '^[<>]' | tr -s ' ' | cut -c1-400)"; done
ls -la $Q/ | head -12

threads() { PIDX=$(pgrep -x strata-host | head -1); echo "pid=$PIDX"
  for t in /proc/$PIDX/task/*; do printf "%s|%s\n" "$(cat $t/comm)" "$(taskset -p $(basename $t) 2>/dev/null | awk '{print $NF}')"; done | sort | uniq -c | sort -rn | head -45; }

watch() { ( while :; do t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1)
    echo "$(date +%T) $1 $t" >> "$TL"
    if [ "$t" -ge 70 ]; then echo "THERMAL_STOP $1 $t" >> "$TL"; systemctl stop $UNIT; break; fi; sleep 2; done ) & echo $! > "$D/.wd-$RD"; }
unwatch() { kill "$(cat "$D/.wd-$RD" 2>/dev/null)" 2>/dev/null; }

launch_arm() {
  CFG="$1"
  systemd-run --unit="$UNIT" --collect \
    -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=900 -p TimeoutStopSec=6 \
    -p WorkingDirectory="$C" \
    -p StandardOutput=append:"$SL" -p StandardError=append:"$SL" \
    -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID \
    "$C/python/bin/python3.12" -m serve.server --engine strata \
    --config "$CFG" \
    --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer \
    --host 127.0.0.1 --port "$PORT" --parallel 1 --lazy --offline --no-fit-max-tokens
  code=000
  for i in $(seq 1 36); do code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:$PORT/v1/models" || true); [ "$code" = "200" ] && break; sleep 5; done
  echo "API_$PORT=$code"
}

probe() { [ "$(date +%s)" -gt "$DEAD" ] && { echo "DEADLINE_SKIP $1" >> "$LOG"; return 1; }
  python3 /root/strata-phase2-20261208/parN.py 1 "$1" "$2" "$3" "$OUT" "http://127.0.0.1:$PORT" >> "$LOG" 2>&1; }

battery() { # $1 = префикс метки: прогрев (грузит модель), 4 коротких, 8K x3, 128K x1
  probe "$1-warm" $P/fill_8k.txt 64 || return 1
  for k in ru_grammar reason_math code_python tech_kv; do probe "$1-$k" $Q/q_$k.txt 384 || return 1; done
  for r in 1 2 3; do probe "$1-8k-r$r" $P/fill_8k.txt 512 || return 1; done
  probe "$1-128k-r1" $P/fill_128k.txt 256 || return 1
}

dprobe() { [ "$(date +%s)" -gt "$DEAD" ] && { echo "DEADLINE_SKIP $1" >> "$LOG"; return 1; }
  NONCE=0 python3 $D/parC2.py 1 "$1" "$2" "$3" "$OUT" "http://127.0.0.1:$PORT" >> "$LOG" 2>&1; }
battery_det() { # $1 = префикс: те же промпты БЕЗ nonce (temp 0 -> те же токены), сравнима сама скорость
  dprobe "$1-warm" $P/fill_8k.txt 64 || return 1
  for r in 1 2 3 4 5; do dprobe "$1-s$r" $Q/q_code_python.txt 384 || return 1; done
  for r in 1 2 3 4; do dprobe "$1-8k-r$r" $P/fill_8k.txt 512 || return 1; done
  for r in 1 2; do dprobe "$1-128k-r$r" $P/fill_128k.txt 256 || return 1; done
}

mprobe() { [ "$(date +%s)" -gt "$DEAD" ] && { echo "DEADLINE_SKIP $1" >> "$LOG"; return 1; }
  NONCE=0 python3 $D/parC2.py 1 "$1" "$2" "$3" "$OUT" "http://127.0.0.1:$PORT" >> "$LOG" 2>&1; }
battery_min() { # $1 = префикс: короткая детерминированная батарея (parC2.py, NONCE=0)
  mprobe "$1-warm" $P/fill_8k.txt 64 || return 1
  for r in 1 2; do mprobe "$1-s$r" $Q/q_code_python.txt 384 || return 1; done     # те же промпты без nonce, что и в battery_det
  for r in 1 2; do mprobe "$1-8k-r$r" $P/fill_8k.txt 512 || return 1; done
}

battery_k128() { # $1 = префикс: упор на длинный контекст — 8K x2, 128K x3 (первый холодный, дальше кэш префикса); промпты без nonce
  dprobe "$1-warm" $P/fill_8k.txt 64 || return 1
  for r in 1 2; do dprobe "$1-8k-r$r" $P/fill_8k.txt 512 || return 1; done
  for r in 1 2 3; do dprobe "$1-128k-r$r" $P/fill_128k.txt 256 || return 1; done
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

# 2. Снимок потоков прода (до остановки), остановка прода
echo "=THREADS_PROD="; threads
systemctl reset-failed "$UNIT" 2>/dev/null; systemctl stop "$UNIT" 2>/dev/null
systemctl stop strata-restored || true; sleep 8
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader

# 3. Варианты по очереди
for V in "$@"; do
  TAG=${RD}-${V}
  systemctl stop $UNIT 2>/dev/null; sleep 6      # один экземпляр в VRAM: прошлый вариант остановить до запуска нового
  [ "$(date +%s)" -gt "$DEAD" ] && { echo "DEADLINE_STOP before $TAG $(date +%T)"; break; }
  n0=$(wc -l < "$SL")
  watch "$V"
  launch_arm "$D2/c2-$V.json"
  if [ "$DET" = 1 ]; then battery_det "$TAG"; elif [ "$MINI" = 1 ]; then battery_min "$TAG"; elif [ "$K128" = 1 ]; then battery_k128 "$TAG"; else battery "$TAG"; fi; rc=$?
  unwatch
  sleep 1
  nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used --format=csv,noheader > "$D/c2-vram-$TAG.txt"
  echo "--- $TAG engine/rc=$rc"
  tail -n +$n0 "$SL" | grep -iE "aux cpus|prompt chunk|resident experts|free with everything|pool workers on|drafter|MTP layer|DFlash2|drafts |accepted|STRATA_SPLIT| declined|out of memory|error" | cut -c1-260 | sort -u | head -16
  echo "--- $TAG threads"; threads | head -30
  echo "=== ${TAG}_DONE $(date +%T) temp_max=$(awk -v u="$V" '$2==u{if($3>m)m=$3} END{print m}' "$TL")"
done

# 4. Остановить тест, восстановить прод
systemctl stop "$UNIT" 2>/dev/null; sleep 8
restore_prod
echo "=PROCS="; ps -eo pid,comm | grep -w strata | grep -v grep
echo "=UNITS="; systemctl is-active strata-restored $UNIT 2>&1
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader
echo "=== CHAIN_DONE $RD $(date +%T) ==="
