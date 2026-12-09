echo "HOST now $(date +%T)"
echo "-- leftover audit/driver processes on host (read-only check):"
pgrep -fa "c5-armed|c4-host-sampler|c5-watch|bash -s 900|c5-arm-" | cut -c1-160
echo "-- ct131:"; pct status 131 2>/dev/null | head -n 3
awk '/^usage_usec/{print "ct131 usage_usec", $2}' /sys/fs/cgroup/lxc/131/cpu.stat
c1=$(awk '/^usage_usec/{print $2}' /sys/fs/cgroup/lxc/131/cpu.stat); sleep 2; c2=$(awk '/^usage_usec/{print $2}' /sys/fs/cgroup/lxc/131/cpu.stat); echo "ct131_cpu_now=$(( (c2-c1)/20000 ))%"
echo "-- gpus:"; nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.draw,power.limit --format=csv,noheader 2>/dev/null
echo "HOST_CHECK_DONE"
