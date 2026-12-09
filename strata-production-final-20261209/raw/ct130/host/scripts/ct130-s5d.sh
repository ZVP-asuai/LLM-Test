set -u
exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g; s/(--?(api-?)?key[= ])[^ ]+/\1***/Ig') 2>&1
L=/var/lib/strata-data/prod-qwen-3.8v-flash-u-256k/engine.log
echo "=== РАЗВЕДКА 5 CT130: на каких картах работал прежний сервер $(date '+%F %T %Z')"
echo "--- журнал движка: строки о картах и загрузке (последние 30 совпадений):"
grep -a -n -i -E 'rtx|gpu-[0-9a-f]{8}|cuda device|no cuda|visible|layer split|device [0-9]|cuda[01] |out of memory|cuda error|failed to' "$L" | tail -n 30 | cut -c1-250
echo "--- журнал юнита, ошибки и загрузки (с 1 декабря):"
journalctl -u qwen-3.8v-flash-u-256k.service --since 2026-12-01 --no-pager 2>/dev/null | grep -a -i -E 'error|fail|cuda|no device|out of memory|loaded|unload|refused|Started|Stopped' | tail -n 25 | cut -c1-250
echo "--- journal: всего строк с 1 декабря: $(journalctl -u qwen-3.8v-flash-u-256k.service --since 2026-12-01 --no-pager 2>/dev/null | wc -l); первая строка: $(journalctl -u qwen-3.8v-flash-u-256k.service --no-pager 2>/dev/null | head -n 1 | cut -c1-120)"
echo "=== конец $(date '+%T')"
