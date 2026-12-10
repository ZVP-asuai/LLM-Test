set -u
F=/var/lib/strata-data/final-20261209; S=$F/ct130/state; C=$F/ct130
exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g') 2>&1
echo "=== шаг 10a (инвентаризация для очистки CT130; ничего не удаляется) $(date '+%F %T') host=$(hostname)"
bash "$C/ct130-cleanup.sh" --dry; echo "cleanup --dry rc=$?"
echo "--- список (ct130/state/cleanup-list.txt: путь, размер, основание):"
cat "$S/cleanup-list.txt"
echo "--- неизвестное (ct130/state/cleanup-list.unknown.txt — сохраняется):"
cat "$S/cleanup-list.unknown.txt"
echo "--- sha256 небольших файлов из списка (до 200 КБ; крупные объекты — каталоги и архивы прежних версий, их полная копия остаётся во внешней резервной копии CT130):"
while IFS=$'\t' read -r p s why; do
  [ -f "$p" ] && [ ! -L "$p" ] && [ "$(stat -c %s "$p")" -lt 200000 ] && sha256sum "$p"
done < "$S/cleanup-list.txt"
echo "--- суммарный размер объектов списка:"
awk -F'\t' '$1 != "UNIT" {print $1}' "$S/cleanup-list.txt" | xargs -r du -sc --block-size=1M 2>/dev/null | tail -n 1
df -h /var/lib/strata-data | tail -n 1
echo "=== шаг 10a завершён $(date '+%F %T')"
