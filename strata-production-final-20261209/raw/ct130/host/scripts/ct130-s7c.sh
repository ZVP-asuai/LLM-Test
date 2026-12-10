set -u
F=/var/lib/strata-data/final-20261209; S=$F/ct130/state; C=$F/ct130
exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g') 2>&1
echo "=== шаг 7c (предварительная проверка и просмотр плана; ничего не меняется) $(date '+%F %T') host=$(hostname)"
bash "$C/ct130-precheck.sh" --before-stop --allow-no-key; echo "precheck rc=$?"
echo
bash "$C/ct130-apply.sh" --dry --no-key; echo "dry rc=$?"
echo
echo "--- проверка запуска отключённо от сеанса (команда sleep 20, сеанс pct exec уже закончился): код выхода '$(cat $S/detach-test.rc 2>&1)', журнал '$(cat $S/detach-test.out 2>&1)'"
echo "=== шаг 7c завершён $(date '+%F %T')"
