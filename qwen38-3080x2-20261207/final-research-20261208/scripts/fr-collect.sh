#!/usr/bin/env bash
# fr-collect.sh — сборка raw-данных final-research-20261208 после завершения dir2c.
# Запуск ЛОКАЛЬНО (Git Bash) из каталога tools: bash fr-collect.sh <out-dir>
set -u
CT=/c/Users/WIN-TEST-AI/Documents/CT128/tools/ct128.sh
OUT=${1:?usage: fr-collect.sh <out-dir>}
R=/root/final-research-20261208
mkdir -p "$OUT/raw"

# 1.jsonl + csv + логи + env
for f in dir2-probes.jsonl dir2c-probes.jsonl dir2-telemetry.csv dir2c-telemetry.csv dir2.log dir2c.log server-env-pre-restart.txt; do
  "$CT" "cat $R/$f" > "$OUT/raw/$f" 2>/dev/null && echo "OK $f $(wc -c < "$OUT/raw/$f")" || echo "FAIL $f"
done

# 2. выжимка серверного лога: slow start + slot released + expert cache + sched (вся сессия исследований + soak-строки 14:11-14:36)
"$CT" 'L=/root/.cache/qengine/logs/qwen3.8-flash-next-qengine.log; grep -E "slow start|slot 0 released|expert cache:|\[sched\]" "$L" | grep -E "^2026-12-08 (14:(1[1-9]|2[0-9]|3[0-6])|1[57]:)" ' > "$OUT/raw/serverlog-dir2-excerpt.txt" 2>/dev/null
echo "OK excerpt $(wc -l < "$OUT/raw/serverlog-dir2-excerpt.txt") lines"

# 3. скан ошибок CUDA/OOM/Xid/Traceback за окно исследований (17:0x-17:3x)
"$CT" 'L=/root/.cache/qengine/logs/qwen3.8-flash-next-qengine.log; grep -inE "CUDA error|out of memory|illegal memory|Traceback|Xid|segmentation|core dumped" "$L" | tail -30; echo "ERROR_SCAN_EXIT=$?"' > "$OUT/raw/error-scan.txt" 2>/dev/null
echo "OK error-scan"

# 4. финальное состояние сервера (после dir2c)
"$CT" 'date -Is; ps aux | grep -E "server/app[.]py|logtee" | grep -v grep | awk "{print \$2, \$9, \$11, \$12, \$13, \$14}"; nvidia-smi --query-gpu=index,temperature.gpu,power.draw,power.limit,memory.used,clocks.sm,utilization.gpu --format=csv,noheader; free -g | head -2; curl -s -m 5 http://127.0.0.1:8080/v1/models | head -c 300; echo; tail -3 /root/final-research-20261208/dir2c.log' > "$OUT/raw/final-state.txt" 2>/dev/null
echo "OK final-state"

# 5. скрипты с CT128 (контрольные копии — совпадают с локальными в tools/)
for f in fr-dir2.sh fr-dir2c-pl260.sh fr-pl270.sh; do
  "$CT" "cat $R/$f" > "$OUT/scripts/$f" 2>/dev/null && echo "OK $f $(wc -c < "$OUT/scripts/$f")" || echo "FAIL $f"
done
echo COLLECT_DONE