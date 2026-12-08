# read-only: host memory, swap, pressure, biggest RSS, container memory limits, then vmstat 1 s
echo "== HOST MEM $(date +%T)"; free -m | head -n 3
grep -E "MemTotal|MemFree|MemAvailable|^Cached|SwapTotal|SwapFree|Dirty|Writeback:" /proc/meminfo | tr -s ' ' | tr '\n' ';'; echo
echo "psi: mem=$(head -n 1 /proc/pressure/memory 2>/dev/null) | io=$(head -n 1 /proc/pressure/io 2>/dev/null) | cpu=$(head -n 1 /proc/pressure/cpu 2>/dev/null)"
echo "== top RSS"; ps -eo pid,rss,comm --sort=-rss | head -n 10 | awk 'NR==1{print; next}{printf "%s %.1fGiB %s | ", $1, $2/1048576, $3} END{print ""}'
echo "== CT memory limits"; for id in 128 131 132 135 136 137 138 140 141 145 146 150 151 152; do pct config $id 2>/dev/null | grep -E "^(memory|swap):" | tr '\n' ' ' | sed "s/^/CT$id /"; echo; done
echo "== VMs"; qm list 2>/dev/null | head -n 8; for id in $(qm list 2>/dev/null | awk 'NR>1 && $3=="running" {print $1}'); do qm config $id | grep -E "^(memory|balloon|name):" | tr '\n' ' ' | sed "s/^/VM$id /"; echo; done
echo "== vmstat 1 s x 75"; vmstat 1 75 | awk 'NR<=2 || NR%3==0'
