# только чтение: какие потоки хоста работают на процессорах 52, 53, 56, 58, 59, 60, 61, 62 (общие для пула движка и соседей)
echo "now $(date +%T)"
ps -eLo psr,pcpu,comm --sort=-pcpu | awk 'NR==1 || ($1==52 || $1==53 || $1==56 || $1==58 || $1==59 || $1==60 || $1==61 || $1==62) && $2 > 0.5' | head -n 24
echo "== top threads overall"
ps -eLo psr,pcpu,comm --sort=-pcpu | head -n 12
echo "== VMs"
ls /sys/fs/cgroup/machine.slice 2>/dev/null | head -n 8; for m in /sys/fs/cgroup/machine.slice/*/; do echo "$m $(cat $m/cpuset.cpus.effective 2>/dev/null) usage=$(awk '/^usage_usec/{print $2}' $m/cpu.stat 2>/dev/null)"; done 2>/dev/null | head -n 10
