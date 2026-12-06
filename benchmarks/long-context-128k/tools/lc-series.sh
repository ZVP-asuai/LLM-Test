#!/bin/bash
# lc-series.sh — серия CT128-QWEN4-LC128K-v1 на CT128. Ждёт завершения GPU-очереди
# матрицы, поднимает токен-оракул, генерирует 12 prompt-файлов, затем прогоняет
# движки по одному (engines.json). Результаты — /root/lc128k/results/<engine>/.
set -u
cd /root/lc128k || exit 1
TOOLS=/root/lc128k/tools

# профиль Strata без --mtp (спекуляции нет)
python3 - << 'EOF'
import json
p = json.load(open("/root/lab-20261206/strata-q4lite.json"))
args = []
skip = False
for a in p["args"]:
    if skip:
        skip = False
        continue
    if a == "--mtp":
        skip = True
        continue
    args.append(a)
p["args"] = args
p["log"] = "/root/lab-20261206/logs/strata-lc128k-engine.log"
json.dump(p, open("/root/lab-20261206/strata-lc128k.json", "w"), indent=1)
print("STRATA_PROFILE_OK")
EOF

until grep -q QUEUE_DONE /root/lab-20261206/logs/queue-gpu.log 2>/dev/null; do sleep 60; done
sleep 20
echo "LC_SERIES_START $(date +%H:%M:%S)"

python3 "$TOOLS/generate-corpus.py" --start-oracle --server http://127.0.0.1:8081 \
  --tasks /root/lc128k/tasks.json --out /root/lc128k/prompts > logs-gen.log 2>&1
GEN=$?
tail -3 logs-gen.log
if [ $GEN -ne 0 ]; then echo "LC_GEN_FAIL"; exit 1; fi

for ENG in llama-b12977 freetoken-023 decodrs seppia-050 rustingstrata-160 strata-0228 qengine-akf; do
  echo "=== $ENG $(date +%H:%M:%S)"
  python3 "$TOOLS/lc-runner.py" --engine "$ENG" --engines /root/lc128k/engines.json \
    --prompts /root/lc128k/prompts --outdir /root/lc128k/results \
    --tasks /root/lc128k/tasks.json >> "logs-runner-$ENG.log" 2>&1
  echo "--- $ENG exit=$? $(date +%H:%M:%S)"
done
echo "LC_SERIES_DONE"
