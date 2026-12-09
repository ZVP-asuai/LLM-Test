# только чтение: виртуальные машины на хосте (потоки KVM), их cgroup и разрешённые процессоры
echo "now $(date +%T)"
for p in $(pgrep -x kvm | head -n 12); do
  echo "pid=$p comm_task=$(cat /proc/$p/comm 2>/dev/null) cg=$(cut -d: -f3 /proc/$p/cgroup 2>/dev/null) affinity=$(taskset -pc $p 2>/dev/null | grep -o '[0-9,-]*$') vm=$(tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | grep -o -E 'name [^ ]+|-name [^ ]+|guest=[^,]+|id [0-9]+' | head -n 1)"
done
echo "== qemu processes"; ps -eo pid,pcpu,etimes,args | grep -E '[q]emu-system' | cut -c1-200 | head -n 6
echo "== their cgroups and cpuset"; for p in $(pgrep -f qemu-system | head -n 6); do c=$(cut -d: -f3 /proc/$p/cgroup); echo "pid=$p cg=$c cpuset=$(cat /sys/fs/cgroup$c/cpuset.cpus.effective 2>/dev/null) threads_affinity=$(taskset -pc $p 2>/dev/null | grep -o '[0-9,-]*$')"; done
