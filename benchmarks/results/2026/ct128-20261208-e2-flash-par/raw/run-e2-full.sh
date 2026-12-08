#!/bin/bash
# e2-full.sh — E2 целиком: после battery2.flag — вернуть Qwen3.8 (tp), пробы temp 0 (tp),
# перезапуск с FLASH_PAR=pp, пробы (pp), побитовая сверка, откат (без FLASH_PAR), проверка.
set -u
E1=/root/e1-3080x2
LOG=/root/.cache/qengine/logs
MODEL="/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1"
cd /root/models-dl/QEngine-pr56

wait_api() { # $1=порт, $2=секунд
  local ok=0 i
  for i in $(seq 1 $(( $2 / 5 ))); do
    sleep 5
    if curl -sS --max-time 4 "http://127.0.0.1:$1/v1/models" 2>/dev/null | grep -q '"data"'; then ok=1; break; fi
  done
  echo "$ok"
}
start_qwen38() { # $1 = доп. env (пусто или FLASH_PAR=pp)
  QE_DEVICES=0,1 FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 \
  FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_BOX_REPORT=1 ${1:-} \
  nohup server/run.sh 8080 --model "$MODEL" --max-ctx 262144 --vision 1 \
    > "$LOG/e2-$(date +%H%M%S).log" 2>&1 &
  echo $!
}
stop_server() {
  pkill -f 'server/app[.]py' 2>/dev/null
  sleep 8
  for i in $(seq 1 24); do
    used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -rn | head -1)
    [ "${used:-9999}" -lt 100 ] && return 0
    sleep 5
  done
  echo "VRAM_NOT_FREED"
}

echo "E2_FULL_START $(date -Is)"
# 0. ждать батарею E1
while [ ! -f $E1/battery2.flag ]; do sleep 15; done
echo "BATTERY2_SEEN $(date -Is)"

# 1. вернуть Qwen3.8 (tp-базовый профиль)
stop_server
SPID=$(start_qwen38 "")
echo "RESTORED_PID=$SPID $(date -Is)"
OK=$(wait_api 8080 600)
echo "RESTORE_API_UP=$OK $(date -Is)"
if [ "$OK" != 1 ]; then echo "E2_FAILED_RESTORE"; date -Is > $E1/e2.flag; exit 1; fi
APID=$(pgrep -f 'server/app[.]py' | head -1)
nohup python3 -I server/logtee.py "$LOG/qwen3.8-flash-next-qengine.log" 64.0 3 "$APID" > /dev/null 2>&1 &

# 2. пробы tp (базовый профиль)
python3 $E1/e2-probes.py $E1/e2-tp.jsonl > $E1/logs-e2-tp.log 2>&1
echo "TP_PROBES_EXIT=$? $(date -Is)"
tail -1 $E1/logs-e2-tp.log

# 3. перезапуск с FLASH_PAR=pp
stop_server
pkill -f 'logtee[.]py' 2>/dev/null
SPID=$(start_qwen38 "FLASH_PAR=pp")
echo "PP_PID=$SPID $(date -Is)"
OK=$(wait_api 8080 600)
echo "PP_API_UP=$OK $(date -Is)"
if [ "$OK" != 1 ]; then
  echo "PP_START_FAILED — откат на базовый профиль"
  tail -10 "$LOG"/e2-*.log | tail -10
  stop_server
  SPID=$(start_qwen38 "")
  OK2=$(wait_api 8080 600)
  echo "ROLLBACK_API_UP=$OK2 $(date -Is)"
  date -Is > $E1/e2.flag; echo "E2_DONE_WITH_ROLLBACK $(date -Is)"; exit 1
fi
grep -m2 -iE "parallel mode|FLASH_PAR" "$LOG"/e2-*.log | tail -2

# 4. пробы pp
python3 $E1/e2-probes.py $E1/e2-pp.jsonl > $E1/logs-e2-pp.log 2>&1
echo "PP_PROBES_EXIT=$? $(date -Is)"
tail -1 $E1/logs-e2-pp.log

# 5. побитовая сверка
python3 - <<'PY' > $E1/e2-compare.txt 2>&1
import json
def load(p):
    return {json.loads(l)["name"]: json.loads(l) for l in open(p, encoding="utf-8")}
tp = load("/root/e1-3080x2/e2-tp.jsonl")
pp = load("/root/e1-3080x2/e2-pp.jsonl")
allok = True
for name in tp:
    a, b = tp[name], pp.get(name)
    if b is None:
        print(name, "PP MISSING"); allok = False; continue
    ce = a.get("content") == b.get("content")
    re_ = a.get("reasoning") == b.get("reasoning")
    fa = a.get("finish") == b.get("finish")
    ta = round(a.get("seconds", 0), 1); tb = round(b.get("seconds", 0), 1)
    ok = ce and re_ and fa
    allok = allok and ok
    print(f"{name}: content={'EQUAL' if ce else 'DIFF'} reasoning={'EQUAL' if re_ else 'DIFF'} finish={a.get('finish')}/{b.get('finish')} sec tp={ta} pp={tb} Δ={round((tb/ta-1)*100,1) if ta else '?'}%")
print("VERDICT:", "BIT-EXACT tp==pp" if allok else "DIFF — pp НЕ побитово равен tp")
PY
cat $E1/e2-compare.txt

# 6. откат: убрать FLASH_PAR, вернуть базовый профиль
stop_server
pkill -f 'logtee[.]py' 2>/dev/null
SPID=$(start_qwen38 "")
echo "ROLLBACK_PID=$SPID $(date -Is)"
OK=$(wait_api 8080 600)
echo "ROLLBACK_API_UP=$OK $(date -Is)"
APID=$(pgrep -f 'server/app[.]py' | head -1)
nohup python3 -I server/logtee.py "$LOG/qwen3.8-flash-next-qengine.log" 64.0 3 "$APID" > /dev/null 2>&1 &
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.limit --format=csv,noheader
curl -sS --max-time 6 http://127.0.0.1:8080/v1/models | head -c 200; echo
date -Is > $E1/e2.flag
echo "E2_DONE $(date -Is)"
