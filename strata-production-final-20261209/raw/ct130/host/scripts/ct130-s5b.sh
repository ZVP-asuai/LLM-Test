set -u
exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g; s/(--?(api-?)?key[= ])[^ ]+/\1***/Ig') 2>&1
F=/var/lib/strata-data/final-20261209
echo "=== ШАГ 5b $(date '+%F %T %Z')"
echo "--- файлы комплекта, которых нет в манифесте:"
(cd /var/lib/strata-data && comm -23 <(find final-20261209 -type f | LC_ALL=C sort) <(awk '{print $2}' final-20261209/ct130/SHA256SUMS.bundle | sed 's#^\*##' | LC_ALL=C sort))
echo "--- строк в манифесте: $(wc -l < "$F/ct130/SHA256SUMS.bundle")"
S=$(find "$F/terminal/0.1.78" -type f -name 'server.py' -path '*serve*' | head -n 3); echo "--- server.py 0.1.78: $S"
for f in $S; do echo "  совпадений: $(grep -c -i -E 'ALLOWED_HOSTS|allowed_hosts' "$f")"; done
grep -r -n -i -E 'ALLOWED_HOSTS|allowed_hosts' "$F/terminal/0.1.78" --include='*.py' 2>/dev/null | cut -c1-300 | head -n 40
echo "--- контекст (0.1.78):"
grep -r -n -i -B2 -A10 -E 'def .*allowed_host|allowed_hosts\b.*(:=|=|not in|in )' "$F/terminal/0.1.78" --include='*.py' 2>/dev/null | cut -c1-230 | head -n 150
echo "=== конец $(date '+%T')"
