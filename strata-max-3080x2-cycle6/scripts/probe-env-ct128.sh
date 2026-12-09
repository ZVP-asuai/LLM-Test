echo "now $(date +%T) epoch_ms=$(date +%s%3N)"
python3 --version
which taskset nvidia-smi curl
echo "== cpu count / proc/stat head"
nproc; head -n 3 /proc/stat | cut -c1-120
echo "cpuset: $(cat /sys/fs/cgroup/cpuset.cpus.effective 2>/dev/null) | cpu.max: $(cat /sys/fs/cgroup/cpu.max 2>/dev/null)"
echo "cpu.stat:"; cat /sys/fs/cgroup/cpu.stat | head -n 8
echo "== psi"; for f in cpu memory io; do echo "$f: $(head -n 1 /sys/pressure/$f 2>&1 | cut -c1-80)"; done
echo "== cpufreq"; ls /sys/devices/system/cpu/cpu22/cpufreq 2>&1 | head -n 12; cat /sys/devices/system/cpu/cpu22/cpufreq/scaling_cur_freq 2>&1
echo "== meminfo/memstat"; grep -E "MemTotal|MemAvailable|Cached|Dirty|Writeback|SwapFree|SwapTotal" /proc/meminfo | tr '\n' ';'; echo
echo "memory.current=$(cat /sys/fs/cgroup/memory.current 2>&1) memory.swap.current=$(cat /sys/fs/cgroup/memory.swap.current 2>&1) memory.max=$(cat /sys/fs/cgroup/memory.max 2>&1)"
ls /sys/fs/cgroup/ | tr '\n' ' '; echo
echo "== io"; ls /sys/block | tr '\n' ' '; echo; head -n 3 /sys/fs/cgroup/io.stat 2>&1 | cut -c1-200
df -h / /var/lib/strata-data /root 2>&1 | sed -n 1,5p
echo "== nvidia-smi"
nvidia-smi --query-gpu=index,utilization.gpu,utilization.memory,power.draw,temperature.gpu,clocks.current.graphics,clocks.current.memory,clocks.current.sm,clocks_throttle_reasons.active,memory.used,clocks.event_reasons.hw_thermal_slowdown --format=csv,noheader,nounits 2>&1
echo "== prod pid threads sample"
P=$(systemctl show -p MainPID --value strata-restored); echo "pid=$P"; for t in /proc/$P/task/*; do printf "%s %s %s\n" "$(basename $t)" "$(cat $t/comm)" "$(cut -d' ' -f14,15,39 $t/stat)"; done | head -n 14
echo "schedstat: $(head -n 2 /proc/$P/task/*/schedstat 2>/dev/null | head -n 4 | tr '\n' ';')"
echo "== prompts"; ls -la /root/qe-lab/prompts/ /root/q-strata/*.txt 2>&1 | head -n 20
