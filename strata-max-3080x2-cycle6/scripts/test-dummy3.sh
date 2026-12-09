#!/bin/bash
# test-dummy3.sh — CT128: регистратор + reconcile на имитаторе (без GPU и без прода). Имитатор пишет строки движка
# в журнал с задержкой, «живой» съём их не видит — после остановки имитатора reconcile дополняет записи из полного журнала.
# usage: test-dummy3.sh <имитатор: now|late> [<req-файл> <журнал движка>]   (для повторного разбора реальных данных)
D6=/root/strata-research-20261208/c6
if [ "$1" = "refile" ]; then
  python3 - "$2" "$3" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("probe", "/root/strata-research-20261208/c6/c6-probe.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print("reconcile ->", m.reconcile(sys.argv[1], sys.argv[2]))
for line in open(sys.argv[1]):
    q = __import__("json").loads(line)
    print("  %-9s tok_s=%s gen=%s/%s prefill_ms=%s drafts=%s/%s src=%s" % (q.get("cat"), q.get("tok_s"), q.get("generated"), (q.get("usage") or {}).get("completion_tokens"), q.get("prefill_ms"), q.get("drafts_ok"), q.get("drafts_n"), q.get("eng_src")))
PY
  exit 0
fi
python3 -m py_compile $D6/c6-probe.py $D6/c6-paired.py $D6/c6-analyze.py $D6/c6-sample.py || exit 1
echo COMPILE_OK
: > /tmp/c6-dummy-engine.log
python3 $D6/c6-dummy.py --port 8099 --elog /tmp/c6-dummy-engine.log --tok-s 300 & DP=$!
sleep 1; : > /tmp/c6-dummy-engine.log
rm -f /tmp/c6-t3-req.jsonl
python3 $D6/c6-probe.py --port 8099 --elog /tmp/c6-dummy-engine.log --out /tmp/c6-t3-req.jsonl --run T3 --cfg SIM --seq short --pid $DP --eng-wait 0.2 2>/dev/null || python3 $D6/c6-probe.py --port 8099 --elog /tmp/c6-dummy-engine.log --out /tmp/c6-t3-req.jsonl --run T3 --cfg SIM --seq short --pid $DP
kill $DP 2>/dev/null; sleep 1
bash $0 refile /tmp/c6-t3-req.jsonl /tmp/c6-dummy-engine.log
echo "--- chunk_dt (число кусочков, последний момент):"; python3 -c "
import json
for l in open('/tmp/c6-t3-req.jsonl'):
    q=json.loads(l); print('  ', q['cat'], len(q.get('chunk_dt') or []), (q.get('chunk_dt') or [None])[-1], 'chunks=', q.get('chunks'))"
echo DUMMY3_DONE
