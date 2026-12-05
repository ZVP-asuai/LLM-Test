# cpu_topo.sh — GPU LAB: топология CPU контейнера CT128 (только чтение): cpuset, SMT-соседи, physical core, L3-домен;
# память работающего движка — по /proc/<pid>/status (VmRSS / VmLck; smaps не читаем — держит mmap-замок).
echo "cpuset: $(cat /sys/fs/cgroup/cpuset.cpus.effective)"
echo "meminfo: $(grep -E 'MemTotal|MemAvailable|Cached|Shmem:' /proc/meminfo | tr -s ' ' | tr '\n' ';')"
echo "cgroup: $(grep -E '^(anon|file|inactive_file|active_file|unevictable) ' /sys/fs/cgroup/memory.stat | tr '\n' ';') limit=$(cat /sys/fs/cgroup/memory.max)"
for c in $(cat /sys/fs/cgroup/cpuset.cpus.effective | tr ',' ' '); do
  case "$c" in *-*) a=${c%-*}; b=${c#*-}; list=$(seq "$a" "$b");; *) list=$c;; esac
  for x in $list; do
    echo "cpu $x sib=$(cat /sys/devices/system/cpu/cpu$x/topology/thread_siblings_list 2>/dev/null) core=$(cat /sys/devices/system/cpu/cpu$x/topology/core_id 2>/dev/null) L3=$(cat /sys/devices/system/cpu/cpu$x/cache/index3/shared_cpu_list 2>/dev/null)"
  done
done
for p in $(pgrep -f '/build/strata' | head -n 4); do
  echo "pid $p cmd=$(tr '\0' ' ' </proc/$p/cmdline 2>/dev/null | cut -c1-120)"
  grep -E '^(VmRSS|RssAnon|RssFile|VmLck|VmPin|Threads)' /proc/$p/status 2>/dev/null | tr '\n' ';'; echo
done
