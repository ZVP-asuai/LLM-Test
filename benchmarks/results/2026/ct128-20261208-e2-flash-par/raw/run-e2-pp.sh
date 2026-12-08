#!/bin/bash
# run-e2-pp.sh — E2, шаг pp (исправление: env вместо ${1} — развёртывание ${1} не становится присваиванием).
# Цепляется после e2.flag (откат e2-full): стоп baseline → сервер с FLASH_PAR=pp → пробы temp 0 →
# побитовая сверка с e2-tp.jsonl → откат на baseline → logtee → флаг.
set -u
E1=/root/e1-3080x2
LOG=/root/.cache/qengine/logs
MODEL="/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1"
cd /root/models-dl/QEngine-pr56

wait_api() {
  local ok=0 i
  for i in $(seq 1 120); do
    sleep 5
    if curl -sS --max-time 4 "http://127.0.0.1:8080/v1/models" 2>/dev/null | grep -q '"data"'; then ok=1; break; fi
  done
  echo "$ok"
}
stop_server() {
  pkill -f 'server/app[.]py' 2>/dev/null
  sleep 8
  for i in $(seq 1 24); do
    used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -rn | head -1)
    [ "${used:-9999}" -lt 100 ] && return 0
    sleep 5
  done
}
start_env() { # $1 = "pp" или "" (baseline)
  if [ "${1:-}" = "pp" ]; then
    env QE_DEVICES=0,1 FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 \
        FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_BOX_REPORT=1 FLASH_PAR=pp \
        nohup server/run.sh 8080 --model "$MODEL" --max-ctx 262144 --vision 1 \
        > "$LOG/e2-pp-$(date +%H%M%S).log" 2>&1 &
  else
    env QE_DEVICES=0,1 FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=1 FLASH_NGRAM=q6 \
        FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192 FLASH_BOX_REPORT=1 \
        nohup server/run.sh 8080 --model "$MODEL" --max-ctx 262144 --vision 1 \
        > "$LOG/e2-baseline-$(date +%H%M%S).log" 2>&1 &
  fi
  echo $!
}

echo "E2_PP_START $(date -Is)"
while [ ! -f $E1/e2.flag ]; do sleep 10; done
echo "E2FULL_FLAG_SEEN $(date -Is)"
stop_server
PPID_=$(start_env pp)
echo "PP_PID=$PPID_ $(date -Is)"
OK=$(wait_api)
echo "PP_API_UP=$OK $(date -Is)"
if [ "$OK" != 1 ]; then
  echo "PP_START_FAILED — откат на baseline"
  tail -12 "$LOG"/e2-pp-*.log 2>/dev/null | tail -12
  stop_server
  start_env "" > /dev/null
  OK2=$(wait_api)
  echo "BASELINE_RESTORED=$OK2 $(date -Is)"
  date -Is > $E1/e2pp.flag; echo "E2_PP_DONE_ROLLBACK $(date -Is)"; exit 1
fi
grep -m3 -iE "parallel mode|FLASH_PAR" "$LOG"/e2-pp-*.log 2>/dev/null | tail -3
python3 $E1/e2-probes.py $E1/e2-pp.jsonl > $E1/logs-e2-pp.log 2>&1
echo "PP_PROBES_EXIT=$? $(date -Is)"
python3 - <<'PY' > $E1/e2-compare.txt 2>&1
import json
def load(p): return {json.loads(l)["name"]: json.loads(l) for l in open(p, encoding="utf-8")}
tp = load("/root/e1-3080x2/e2-tp.jsonl")
pp = load("/root/e1-3080x2/e2-pp.jsonl")
allok = True
for name in tp:
    a, b = tp[name], pp.get(name)
    if b is None:
        print(name, "PP MISSING"); allok = False; continue
    ce = a.get("content") == b.get("content")
    rr = a.get("reasoning") == b.get("reasoning")
    fa = a.get("finish") == b.get("finish")
    ta = a.get("seconds", 0); tb = b.get("seconds", 0)
    ok = ce and rr and fa; allok = allok and ok
    d = round((tb / ta - 1) * 100, 1) if ta else "?"
    print(f"{name}: content={'EQUAL' if ce else 'DIFF'} reasoning={'EQUAL' if rr else 'DIFF'} finish={a.get('finish')}/{b.get('finish')} sec tp={ta} pp={tb} d={d}%")
print("VERDICT:", "BIT-EXACT tp==pp" if allok else "DIFF — pp НЕ побитово равен tp")
PY
cat $E1/e2-compare.txt
stop_server
start_env "" > /dev/null
OK=$(wait_api)
echo "BASELINE_RESTORED=$OK $(date -Is)"
APID=$(pgrep -f 'server/app[.]py' | head -1)
nohup python3 -I server/logtee.py "$LOG/qwen3.8-flash-next-qengine.log" 64.0 3 "$APID" > /dev/null 2>&1 &
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.limit --format=csv,noheader
curl -sS --max-time 6 http://127.0.0.1:8080/v1/models 2>/dev/null | head -c 150; echo
date -Is > $E1/e2pp.flag
echo "E2_PP_DONE $(date -Is)"
