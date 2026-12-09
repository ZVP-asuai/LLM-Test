set -u
exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g; s/(--?(api-?)?key[= ])[^ ]+/\1***/Ig') 2>&1
echo "=== ШАГ 5: доставка комплекта в CT130 $(date '+%F %T %Z')"
T=/root/strata-final-0229-bundle.tar
ls -la "$T" || exit 1
echo "сумма архива: $(sha256sum "$T" | cut -d' ' -f1) (ожидается 35809132582f2860cbe3838f7360625d5602b304d8d586fde9b61d728bc0d614)"
mkdir -p /var/lib/strata-data
tar -C /var/lib/strata-data -xf "$T"; echo "tar rc=$?"
rm -f "$T"; echo "архив из контейнера удалён (копия осталась на хосте в /root): $(ls "$T" 2>&1 | cut -c1-80)"
F=/var/lib/strata-data/final-20261209
echo "файлов в комплекте: $(find "$F" -type f | wc -l) (эталон 5480)"
echo "сумма манифеста: $(sha256sum "$F/ct130/SHA256SUMS.bundle" | cut -d' ' -f1) (эталон cdce5d42d78f364f3c359db74803462fb8c928c718d1fa1af9db76f9eb59c485)"
df -h /var/lib/strata-data | tail -n 1
echo "--- прежний экземпляр после распаковки: $(systemctl is-active qwen-3.8v-flash-u-256k.service), HTTP без ключа $(curl -s -o /dev/null -m 10 -w '%{http_code}' http://127.0.0.1:8080/v1/models)"
echo "=== конец $(date '+%T')"
