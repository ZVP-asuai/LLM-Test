#!/bin/bash
# ct131-ladder.sh — Э9: контрольные прогоны 8/32/64/128/256/384K (2 повтора,
# холодный контекст) на боевом профиле CT131; сравнение с ladder CT128
# (база ed45338). На время прогонов systemd-сервис останавливается — сервер
# поднимает runner с идентичным start-профилем.
set -u
cd /root/ct131-test
echo "LADDER_START $(date '+%F %H:%M')"
systemctl stop qengine-qwen4-akf; sleep 5
for W in 8192 32768 65536 131072 262144 393216; do
  K=$((W/1024))
  python3 -I tools/lc-runner.py --engine qf131 --engines engines-131.json \
    --tasks "tasks-$W.json" --prompts "prompts-${K}K" \
    --outdir "results-ladder-${K}K" > "logs-ladder-${K}K.log" 2>&1
  echo "LADDER_${K}K_EXIT=$? $(grep -oE 'ENGINE_DONE.*' "logs-ladder-${K}K.log" | tail -1)"
done
python3 -I tools/qf_summarize.py /root/ct131-test > logs-summarize.log 2>&1
echo "SUMMARIZE_EXIT=$? $(tail -1 logs-summarize.log)"
systemctl start qengine-qwen4-akf
echo "SERVICE_RESTARTED $(systemctl is-active qengine-qwen4-akf)"
echo "LADDER_DONE $(date '+%F %H:%M')" > ct131-ladder.flag
