# read-only: host-side per-CPU busy for the lab's 24 logical CPUs (all tenants), top cgroups by CPU, memory
CPUS="0 4 18 19 20 22 36 42 43 44 46 47 48 49 50 52 53 56 58 59 60 61 62 63"
snap() { for c in $CPUS; do read -r a b d e rest < <(grep "^cpu$c " /proc/stat); echo "$c $((a+b+d)) $((a+b+d+e))"; done; }
declare -A P; prev=$(snap)
echo "sched_schedstats=$(cat /proc/sys/kernel/sched_schedstats 2>/dev/null) schedstat_file=$(ls /proc/1/task/1/schedstat 2>/dev/null)"
for i in $(seq 1 225); do
  sleep 1; cur=$(snap)
  line=$(paste <(echo "$prev") <(echo "$cur") | awk '{dt=$5-$2; if (dt>0) {b=100*(dt-($6-$3))/dt; if (b>=5) printf "%s:%d ", $1, b}}')
  echo "T $(date +%T) hostcpu: $line"; prev=$cur
  if [ $((i % 5)) -eq 0 ]; then
    for d in $(find /sys/fs/cgroup -maxdepth 2 -name cpu.stat 2>/dev/null | xargs -r -n1 dirname); do a=$(awk '/^usage_usec/{print $2}' $d/cpu.stat 2>/dev/null); p=${P[$d]:-}; if [ -n "$a" ] && [ -n "$p" ]; then echo "CG $(( (a-p)/50000 ))% ${d#/sys/fs/cgroup}"; fi; P[$d]=$a; done | sort -k2 -rn | head -n 7 | tr '\n' ';'
    grep -E "MemAvailable|^Cached" /proc/meminfo | tr -s ' \n' ' '; echo " kswapd=$(ps -eo pcpu,comm | grep -w kswapd0 | awk '{print $1}')"
  fi
done
