#!/bin/bash
# final-rollback.sh — возврат CT128 к прежней проверенной конфигурации (прод на :8080, config-run-pin.json, прежний
# сценарий c5-arm-restore.sh). Останавливает и отключает юнит strata-final, дожидается освобождения памяти карт и
# запускает прежний сценарий восстановления. Ничего не удаляет: юнит, конфигурации и комплект остаются в
# /var/lib/strata-data/final-20261209. Обратный переход: systemctl stop strata-restored; systemctl enable --now strata-final
# usage (с хоста): pct exec 128 -- bash /var/lib/strata-data/final-20261209/bin/final-rollback.sh
F=/var/lib/strata-data/final-20261209
echo "FINAL_ROLLBACK $(date '+%F %T')"
systemctl disable --now strata-final.service 2>&1 | grep -v '^$'
for i in $(seq 1 60); do
  m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -n | tail -n 1)
  [ "${m:-9999}" -lt 1024 ] && break
  sleep 2
done
bash /root/strata-research-20261208/c5-arm-restore.sh config-run-pin.json
echo "FINAL_ROLLBACK_END $(date '+%F %T'): strata-final=$(systemctl is-active strata-final) strata-restored=$(systemctl is-active strata-restored 2>&1)"
