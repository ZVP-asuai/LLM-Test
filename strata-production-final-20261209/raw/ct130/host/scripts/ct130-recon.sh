exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g; s/(--?(api-?)?key[= ])[^ ]+/\1***/Ig') 2>&1
echo "=== РАЗВЕДКА CT130 $(date '+%F %T %Z') host=$(hostname)"
echo "--- кто слушает 8080:"; ss -Hltnp 'sport = :8080' 2>&1 | cut -c1-220
echo "--- процессы strata/serve (по памяти):"; ps -eo pid,user,etimes,rss,args --sort=-rss | grep -i -E 'strata|serve\.server|terminal/0\.' | grep -v grep | cut -c1-260 | head -n 20
echo "--- юниты и файлы юнитов со strata:"; systemctl list-units --all --no-legend --plain 'strata*' 2>/dev/null | cut -c1-160; systemctl list-unit-files --no-legend --plain 'strata*' 2>/dev/null | cut -c1-160
ls -la /etc/systemd/system/ | grep -i -E 'strata'; ls -la /etc/systemd/system/*.wants 2>/dev/null | grep -i strata
echo "--- таймеры:"; systemctl list-timers --all --no-pager 2>/dev/null | grep -i -E 'strata|NEXT' | cut -c1-200
echo "--- тексты юнитов (секреты скрыты):"; for f in /etc/systemd/system/strata*; do [ -f "$f" ] && { echo "##### $f"; cut -c1-260 "$f"; }; done
echo "--- /etc/strata:"; ls -la /etc/strata 2>&1
echo "--- файлы, где упоминается STRATA_API_KEY (только имена):"; grep -r -l 'STRATA_API_KEY' /etc/systemd/system /etc/strata /etc/default /etc/environment 2>/dev/null
echo "--- старые данные (МиБ):"; du -sm /var/lib/strata-data/* 2>/dev/null | sort -rn | head -n 20
echo "--- память, загрузка:"; free -g | head -n 3; uptime
echo "=== конец разведки $(date '+%T')"
