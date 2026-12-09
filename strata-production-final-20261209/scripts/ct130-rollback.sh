#!/bin/bash
# ct130-rollback.sh — возврат CT130 к прежней конфигурации Strata (запускать внутри CT130 от root):
#   pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-rollback.sh
# Останавливает и отключает strata-final.service и возвращает прежние экземпляры Strata в то состояние, в котором они
# были до переноса (список и состояние сохраняет ct130-apply.sh в ct130/state/old-units.txt). Прежняя конфигурация
# не менялась и не удалялась — возвращать больше нечего. Вызывается автоматически, если перенос не удался.
set -u
F=/var/lib/strata-data/final-20261209
UNIT=/etc/systemd/system/strata-final.service
STATE=$F/ct130/state/old-units.txt
echo "=== ct130-rollback $(date '+%F %T')"
if [ -f "$UNIT" ]; then
  systemctl disable --now strata-final.service 2>&1 | grep -v '^$' | sed 's/^/      /'
  for i in $(seq 1 60); do
    m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -n | tail -n 1)
    [ "${m:-9999}" -lt 1024 ] && break
    sleep 2
  done
  echo "      strata-final остановлен и отключён; память карт: $(nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr '\n' ' ')MiB"
else
  echo "      юнит strata-final не установлен — возвращаются только прежние экземпляры"
fi
if [ -s "$STATE" ]; then
  while read -r u en act; do
    [ -n "$u" ] || continue
    if [ "$en" = enabled ]; then systemctl enable "$u" 2>&1 | sed 's/^/      /'; fi
    if [ "$act" = active ]; then systemctl start "$u" && echo "      снова запущен $u (до переноса был: $en, $act)"; fi
  done < "$STATE"
else
  echo "      список прежних юнитов не найден ($STATE) — включите прежний экземпляр вручную: systemctl enable --now strata@<имя>"
fi
sleep 5
echo "--- состояние:"; systemctl list-units --all --no-legend --plain 'strata*' | sed 's/^/      /'
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader | sed 's/^/      /'
echo "=== ct130-rollback завершён $(date '+%F %T')"
