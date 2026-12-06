#!/bin/bash
# lc-stage.sh — драйвер этапа CT128-QWEN4-LC128K-v1 (rev2, этапы A/B/C).
# usage: lc-stage.sh <STAGE> <tasks_csv> <engines_csv> [timeout_min_per_engine]
# Примеры:
#   lc-stage.sh A lc01-multi-needle,lc06-engineering-report llama-b12977,freetoken-023,... 45
#   lc-stage.sh B lc02-fault-search,lc03-cross-document-join,lc04-revision-conflict,lc05-timeline eng1,eng2 75
# Resume встроен в lc-runner: достоверные ok-записи (sha текущего корпуса) не повторяются.
set -u
cd /root/lc128k || exit 1
STAGE=${1:?stage}; TASKS=${2:?tasks}; ENGS=${3:?engines}; TMO=${4:-45}
TOOLS=/root/lc128k/tools
mkdir -p results
echo "LC_${STAGE}_START $(date +%H:%M:%S) tasks=$TASKS"
for ENG in ${ENGS//,/ }; do
  echo "=== $STAGE $ENG $(date +%H:%M:%S)"
  timeout $((TMO * 60)) python3 "$TOOLS/lc-runner.py" --engine "$ENG" \
    --engines /root/lc128k/engines.json --prompts /root/lc128k/prompts \
    --outdir /root/lc128k/results --tasks /root/lc128k/tasks.json \
    --only-tasks "$TASKS" >> "logs-$STAGE-$ENG.log" 2>&1
  echo "--- $ENG exit=$? $(date +%H:%M:%S)"
done
echo "LC_${STAGE}_DONE"
