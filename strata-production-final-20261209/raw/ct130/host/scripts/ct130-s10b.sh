set -u
F=/var/lib/strata-data/final-20261209; S=$F/ct130/state
exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g') 2>&1
echo "=== шаг 10b (проверка перед удалением; ничего не удаляется) $(date '+%F %T') host=$(hostname)"
echo "--- пути в config-ct130.json:"; grep -o '"/[^"]*"' "$F/config-ct130.json" | sort -u | cut -c1-200
echo "--- пути в журнале движка (частота):"; grep -a -o '/var/lib/strata-data/[A-Za-z0-9._-]*\|/opt/[A-Za-z0-9._-]*' "$F/logs/engine-ct130.log" | sort | uniq -c | sort -rn | head -n 10
echo "--- библиотеки движка и Python вне системных каталогов:"
ldd "$F/engine/0.1.73-linux-x86_64-cuda-cuda13/strata" | grep -v 'linux-vdso\|ld-linux\|/lib/x86_64-linux-gnu\|/usr/lib/x86_64-linux-gnu' | cut -c1-200
echo "--- упоминания удаляемого в конфигурации, юните и сценариях:"
grep -l 'strata-0221\|strata-latest\|strata-ab-lookup\|strata-data/mtp\|strata-data/packs\|strata-data/models\|dflash2\|vram-reserve' "$F/config-ct130.json" /etc/systemd/system/strata-final.service "$F"/ct130/*.sh "$F"/ct130/*.py 2>/dev/null
echo "--- открытые файлы работающей службы вне нового каталога и системы:"
P=$(systemctl show strata-final -p MainPID --value); ls -l /proc/$P/fd 2>/dev/null | awk '{print $NF}' | grep '^/' | grep -v "^$F\|^/dev\|^/proc\|^/sys\|pipe\|socket\|anon_inode\|^/tmp" | sort -u | head -n 12
for c in $(pgrep -f "final-20261209/engine" | head -n 3); do ls -l /proc/$c/fd 2>/dev/null | awk '{print $NF}' | grep '^/' | grep -v "^$F\|^/dev\|^/proc\|^/sys\|pipe\|socket\|anon_inode" | sort -u | head -n 12; done
echo "--- /tmp/strata-* (возраст):"; ls -ld --time-style=long-iso /tmp/strata-* 2>&1 | cut -c1-150
echo "--- что такое /opt/strata-*:"; ls -ld --time-style=long-iso /opt/strata-* | cut -c1-150; du -sh /opt/strata-latest/* 2>/dev/null | head -n 8
echo "--- /var/lib/strata-data/models:"; ls -la --time-style=long-iso /var/lib/strata-data/models | head -n 10 | cut -c1-150
echo "--- суммы трёх юнитов:"; sha256sum /etc/systemd/system/strata-night-unload.service /etc/systemd/system/strata-night-unload.timer /etc/systemd/system/qwen-3.8v-flash-u-256k.service
echo "--- неопознанные каталоги прежних работ (размер, изменение, содержимое):"
for d in /root/ab-20261124 /root/rollback-inference-20261106 /root/rollback-strata-0213-20261116T1030 /root/router-timer-before-20261112 /root/ufw-backup-20261105-strata; do
  echo "== $d: $(du -sh "$d" 2>/dev/null | cut -f1), изменён $(stat -c %y "$d" 2>/dev/null | cut -c1-16)"
  ls -la --time-style=long-iso "$d" 2>/dev/null | head -n 12 | cut -c1-150
done
echo "--- первый уровень /root и /opt:"; ls -la --time-style=long-iso /root | cut -c1-140; ls -la --time-style=long-iso /opt | cut -c1-140
df -h / | tail -n 1
echo "=== шаг 10b завершён $(date '+%F %T')"
