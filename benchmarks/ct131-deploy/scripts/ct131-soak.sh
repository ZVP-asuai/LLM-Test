#!/bin/bash
# ct131-soak.sh — Э10: обёртка 8-часового теста стабильности (ct131-soak.py)
# против БОЕВОГО systemd-сервера. Запуск на CT131:
#   systemd-run --unit=ct131-soak --collect bash /root/ct131-test/ct131-soak.sh
set -u
cd /root/ct131-test
echo "SOAK_START $(date '+%F %H:%M')"
if ! systemctl is-active --quiet qengine-qwen4-akf; then
  echo "SOAK_ABORT service not active $(date '+%F %H:%M')" > ct131-soak.flag
  exit 1
fi
python3 -I ct131-soak.py > logs-soak-main.log 2>&1
echo "SOAK_PY_EXIT=$? $(date '+%F %H:%M')"
# после теста сервер обязан остаться активным (самопроверка systemd-политики)
echo "SERVICE_AFTER $(systemctl is-active qengine-qwen4-akf)"
