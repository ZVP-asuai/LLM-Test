# state2.sh — итоговое состояние CT128 после финальной задачи (только чтение, ничего не меняет)
NOW() { date '+%F %T'; }
echo "NOW $(NOW)"
echo "--- units"
systemctl list-unit-files 'strata*' --no-pager 2>&1
systemctl list-units 'strata*' --all --no-pager 2>&1 | head -n 8
echo "--- strata-final"
systemctl show strata-final -p ActiveState -p SubState -p UnitFileState -p Result -p NRestarts -p ExecMainStatus -p ExecMainStartTimestamp -p MainPID -p TimeoutStopUSec -p TimeoutStartUSec --no-pager
echo "--- api"
curl -s -m 10 -o /dev/null -w "health=%{http_code}\n" http://127.0.0.1:8080/health
curl -s -m 10 http://127.0.0.1:8080/v1/models | head -c 600; echo
echo "--- gpus"
nvidia-smi --query-gpu=index,name,uuid,pci.bus_id,memory.used,memory.total,temperature.gpu,power.draw,power.limit,power.max_limit,power.min_limit,clocks.sm,clocks.max.sm,utilization.gpu,driver_version --format=csv
nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv
echo "--- top processes by RSS"
ps -eo pid,user,rss,etimes,comm,args --sort=-rss | head -n 5 | cut -c1-200
echo "--- free"
free -g | head -n 3
echo "--- disk"
df -h / /var/lib/strata-data /dev/shm 2>&1
du -sh /var/lib/strata-data/final-20261209 2>/dev/null
du -sh /var/lib/strata-data/final-20261209/* 2>/dev/null
ls -la /dev/shm 2>/dev/null | head -n 8
echo "--- journal errors since final unit start"
journalctl -u strata-final --since "2026-12-09 19:35:00" -p err --no-pager 2>&1 | tail -n 5
echo "--- kernel: NVRM/Xid/OOM messages today"
journalctl -k --since "2026-12-09 18:55:00" --no-pager 2>&1 | grep -i -E "NVRM|Xid|out of memory|oom-kill|killed process" | tail -n 10
echo "STATE2_END $(NOW)"
