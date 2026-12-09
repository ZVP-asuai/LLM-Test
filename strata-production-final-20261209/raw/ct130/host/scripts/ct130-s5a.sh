echo "=== ШАГ 5a, внутри CT130 $(date '+%F %T %Z') host=$(hostname)"
echo "--- место до доставки:"; df -h / /root /var/lib/strata-data 2>&1
echo "--- юниты Strata:"; systemctl list-units --all --no-legend --plain 'strata*' 2>/dev/null | cut -c1-160
systemctl list-unit-files --no-legend --plain 'strata*.service' 2>/dev/null | cut -c1-160
echo "--- память карт:"; nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
echo "--- пользователь, ключ, порт 8080:"; id strata 2>&1; ls -l /etc/strata/ 2>&1; (ss -Hltn 'sport = :8080' 2>/dev/null || true)
echo "--- /var/lib/strata-data и смонтированное хранилище:"; ls -la /var/lib/strata-data 2>&1 | head -n 30; findmnt -no TARGET,SOURCE,FSTYPE,OPTIONS /mnt/models-store 2>&1
echo "=== конец $(date '+%T')"
