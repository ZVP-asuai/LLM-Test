exec > >(sed -u -E 's/((STRATA_)?API_?KEY|TOKEN|PASSWORD|SECRET)=[^ "]*/\1=***/Ig; s/(Bearer)[[:space:]]+[A-Za-z0-9._~+\/=-]+/\1 ***/g; s/(--?(api-?)?key[= ])[^ ]+/\1***/Ig') 2>&1
echo "=== РАЗВЕДКА 2 CT130 $(date '+%F %T %Z')"
P=$(ss -Hltnp 'sport = :8080' 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -n 1); echo "pid слушателя 8080: $P"
echo "--- процесс:"; ps -o pid,ppid,user,lstart,cmd -p "$P" 2>&1 | cut -c1-1200
echo "--- cwd: $(readlink /proc/$P/cwd 2>&1)"
echo "--- имена переменных окружения процесса (без значений):"; tr '\0' '\n' < /proc/$P/environ 2>/dev/null | sed 's/=.*//' | sort | tr '\n' ' '; echo
echo "--- STRATA_API_KEY в окружении процесса задан: $(tr '\0' '\n' < /proc/$P/environ 2>/dev/null | grep -c '^STRATA_API_KEY=')"
echo "--- ответ API без ключа (изнутри CT130):"; curl -s -o /dev/null -m 10 -w 'HTTP %{http_code}\n' http://127.0.0.1:8080/v1/models
C=$(tr '\0' ' ' < /proc/$P/cmdline | sed -n 's/.*--config \([^ ]*\).*/\1/p'); echo "--- конфигурация старого сервера: $C (значения полей key/token/secret скрыты)"
python3 - "$C" <<'PY'
import json, sys, re
try:
    d = json.load(open(sys.argv[1]))
    def m(o):
        if isinstance(o, dict): return {k: ("***" if re.search(r"key|token|secret|passw", k, re.I) else m(v)) for k, v in o.items()}
        if isinstance(o, list): return [m(x) for x in o]
        return o
    print(json.dumps(m(d), ensure_ascii=False, indent=1)[:3500])
except Exception as e: print("не прочитан:", e)
PY
echo "--- чем запускается при старте контейнера (только имена файлов):"
grep -r -l -i -E 'serve\.server|strata-0221' /etc/rc.local /etc/cron.d /etc/crontab /var/spool/cron /etc/systemd/system /lib/systemd/system /etc/init.d /etc/profile.d /etc/bash.bashrc /root/.bashrc /root/.profile /home/*/.profile /home/*/.bashrc 2>/dev/null | head -n 20
echo "root crontab (strata/serve/reboot):"; crontab -l 2>/dev/null | grep -v '^#' | grep -i -E 'strata|serve|reboot'
echo "crontab strata:"; crontab -l -u strata 2>/dev/null | grep -v '^#' | grep -i -E 'strata|serve|reboot'
echo "rc.local:"; ls -la /etc/rc.local 2>&1; [ -f /etc/rc.local ] && cut -c1-260 /etc/rc.local
echo "--- сценарии запуска в /opt и данных (имена):"; ls -la /opt/strata-0221 2>&1 | head -n 20; ls -la /opt/strata-0221/.local/state/strata/launch 2>&1 | head -n 15
grep -r -l -i -E 'serve\.server' /opt/strata-0221 --include='*.sh' 2>/dev/null | head -n 10
echo "--- обращения к порту 8080 сейчас (адрес клиента, число соединений):"; ss -Htn state established '( sport = :8080 )' 2>/dev/null | awk '{print $5}' | sed 's/:[0-9]*$//' | sort | uniq -c
echo "--- таймер ночной выгрузки: enabled=$(systemctl is-enabled strata-night-unload.timer 2>&1) active=$(systemctl is-active strata-night-unload.timer 2>&1)"; ls -la /etc/systemd/system/timers.target.wants/ 2>&1 | grep -i strata
echo "=== конец $(date '+%T')"
