#!/bin/bash
# run-bat-qengine2.sh — pass 2 батареи QEngine A-KF: протокольная адаптация --off-as none
# (QEngine: "Conflicting thinking settings: enable_thinking=true with reasoning_effort=off").
# pass 1 сохранён отдельным файлом; здесь полный прогон tasks-v2 + FC + телеметрия.
cd /root/lab-20261206 || exit 1
pgrep -f "server/app.py" > /dev/null || { echo "server not running"; exit 1; }
MODEL=$(python3 -c 'import json,urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8085/v1/models"))["data"][0]["id"])' 2>/dev/null)
echo "MODEL_ID=$MODEL"
rm -f /tmp/tele.stop
TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh results/lab-20261206-tele-qengine-akf-pass2.csv &
python3 run-battery.py --url http://127.0.0.1:8085/v1 --model "$MODEL" --off-as none \
  --tasks tasks-v2.json --out results/lab-20261206-qengine-akf-pass2.jsonl 2>&1 | tail -2
touch /tmp/tele.stop; sleep 2
python3 run-tools.py --url http://127.0.0.1:8085/v1 --model "$MODEL" --tasks tasks-fc.json --out results/lab-20261206-qengine-fc-pass2.jsonl 2>&1 | tail -5
python3 summarize.py results/lab-20261206-qengine-akf-pass2.jsonl
