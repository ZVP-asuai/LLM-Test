echo "now $(date +%T) epoch_ms=$(date +%s%3N)"
python3 --version; nproc; uname -r
echo "== cpuset lxc"
for i in 128 130 131 132 135 136 137 138 145; do echo "$i: $(cat /sys/fs/cgroup/lxc/$i/cpuset.cpus.effective 2>/dev/null) cpu.max=$(cat /sys/fs/cgroup/lxc/$i/cpu.max 2>/dev/null) usage=$(awk '/^usage_usec/{print $2}' /sys/fs/cgroup/lxc/$i/cpu.stat 2>/dev/null)"; done
ls /sys/fs/cgroup/lxc/ | tr '\n' ' '; echo
echo "== cpufreq"
ls /sys/devices/system/cpu/cpu22/cpufreq 2>&1 | tr '\n' ' '; echo
cat /sys/devices/system/cpu/cpu22/cpufreq/scaling_driver /sys/devices/system/cpu/cpu22/cpufreq/scaling_governor /sys/devices/system/cpu/cpu22/cpufreq/scaling_cur_freq /sys/devices/system/cpu/cpu22/cpufreq/cpuinfo_cur_freq 2>&1 | tr '\n' ' '; echo
ls /sys/devices/system/cpu/cpufreq 2>&1 | tr '\n' ' '; echo; cat /sys/devices/system/cpu/cpufreq/policy0/*cur_freq 2>&1 | head -n 3
echo "== thp/vm"
for f in /sys/kernel/mm/transparent_hugepage/enabled /sys/kernel/mm/transparent_hugepage/defrag /sys/kernel/mm/transparent_hugepage/khugepaged/scan_sleep_millisecs /proc/sys/vm/compaction_proactiveness /proc/sys/vm/swappiness /proc/sys/vm/zone_reclaim_mode /proc/sys/vm/min_free_kbytes /proc/sys/vm/watermark_scale_factor /proc/sys/vm/nr_hugepages; do echo "$f = $(cat $f 2>&1 | tr '\n' ' ')"; done
echo "== psi"; for f in cpu memory io; do echo "$f: $(cat /sys/fs/pressure/$f 2>&1 | tr '\n' ';')"; done
echo "== kthreads"
for p in /proc/[0-9]*; do c=$(cat $p/comm 2>/dev/null); case "$c" in kcompactd*|khugepaged|kswapd*|ksoftirqd*) echo "$(basename $p) $c $(cut -d' ' -f14,15 $p/stat)";; esac; done | head -n 12
echo "== vmstat keys"; grep -E "^(compact_stall|compact_fail|compact_success|thp_fault_alloc|thp_collapse_alloc|pgmajfault|allocstall_normal|allocstall_movable|pgpgin|pgpgout|pswpin|pswpout|pgsteal_direct|pgscan_direct|oom_kill|kswapd_low_wmark_hit_quickly|kswapd_high_wmark_hit_quickly|pageoutrun|thp_fault_fallback|thp_file_fallback) " /proc/vmstat | tr '\n' ';'; echo
echo "== mem"; grep -E "MemTotal|MemAvailable|Cached|Dirty|Writeback|SwapFree|SwapTotal|Slab|SReclaimable|SUnreclaim|AnonPages|Shmem:" /proc/meminfo | tr '\n' ';'; echo
echo "== block"; ls /sys/block | tr '\n' ' '; echo; cat /sys/block/nvme0n1/stat 2>&1
echo "== gpu"; which nvidia-smi; nvidia-smi --query-gpu=index,utilization.gpu,power.draw,temperature.gpu,clocks.current.graphics,memory.used --format=csv,noheader,nounits 2>&1 | head -n 4
echo "== load"; cat /proc/loadavg; grep -E "^(procs_running|procs_blocked)" /proc/stat | tr '\n' ';'; echo
