#!/usr/bin/env bash
# snapshot_ct128.sh — снимок состояния CT128 для GPU LAB.
# Только чтение: ничего не устанавливает, не меняет, не создаёт нагрузку.
# Вывод — в stdout.
export LC_ALL=C

sec() { printf '\n===== %s =====\n' "$1"; }
run() { sec "$1"; shift; "$@" 2>&1; }
sh_() { sec "$1"; shift; bash -c "$*" 2>&1; }

# Защита от запуска не в том контейнере.
[ "$(hostname)" = llm-test-128 ] || { echo "REFUSE: hostname=$(hostname), expected llm-test-128" >&2; exit 3; }

run "identity" hostname
run "date" date -Is
run "uptime" uptime
sh_ "os" 'head -4 /etc/os-release; uname -a'
sh_ "cpu" "nproc; lscpu | grep -E '^(Architecture|CPU\(s\)|Thread|Core|Socket|NUMA|Vendor|Model name|CPU max MHz|L2|L3)'"
sh_ "cpuset / cgroup limits" 'taskset -pc $$; cat /sys/fs/cgroup/cpuset.cpus.effective 2>&1; cat /sys/fs/cgroup/cpu.max 2>&1; cat /sys/fs/cgroup/memory.max 2>&1'
run "memory" free -g
sh_ "meminfo" "grep -E '^(MemTotal|MemFree|MemAvailable|Buffers|Cached|Shmem|AnonHugePages|HugePages_Total|HugePages_Free)' /proc/meminfo"
sh_ "cgroup memory / numa" 'cat /sys/fs/cgroup/memory.current 2>&1; cat /sys/fs/cgroup/memory.numa_stat 2>&1 | head -20'
sh_ "thp" 'cat /sys/kernel/mm/transparent_hugepage/enabled 2>&1'
sh_ "numa nodes visible" 'ls /sys/devices/system/node/ 2>&1 | tr "\n" " "; echo; numactl -H 2>&1 | head -20'
sh_ "cpufreq" 'cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>&1; cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq 2>&1'
sh_ "cmdline / iommu visibility" 'cat /proc/cmdline 2>&1; ls /sys/kernel/iommu_groups 2>&1 | head -3'
sh_ "dmesg access" 'dmesg 2>&1 | tail -3'
run "gpu list" nvidia-smi -L
run "nvidia-smi summary" nvidia-smi
run "nvidia-smi query" nvidia-smi --query-gpu=index,uuid,pci.bus_id,pci.device_id,pci.sub_device_id,name,vbios_version,memory.total,memory.used,temperature.gpu,power.draw,power.limit,power.default_limit,power.min_limit,power.max_limit,clocks.current.graphics,clocks.current.memory,pcie.link.gen.max,pcie.link.gen.current,pcie.link.width.max,pcie.link.width.current,driver_version --format=csv
run "gpu apps" nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv
run "nvidia-smi -q" nvidia-smi -q
run "topo" nvidia-smi topo -m
run "driver version" cat /proc/driver/nvidia/version
sh_ "driver gpus information" 'for g in /proc/driver/nvidia/gpus/*; do echo "-- $g"; cat "$g/information"; done'
sh_ "dev nodes" 'ls -la /dev/nvidia* 2>&1'
sh_ "lspci nvidia" 'lspci -Dnn 2>&1 | grep -i -E "nvidia|10de"'
sh_ "lspci -vv nvidia (filtered)" 'for b in $(lspci -Dnn 2>/dev/null | grep -i "10de:" | awk "{print \$1}"); do echo "## $b"; lspci -s "$b" -vv 2>&1 | grep -E "^[0-9a-f]|Physical Slot|DevSel|LnkCap:|LnkSta:|LnkCtl:|Region [0-9]:|Resizable BAR|BAR [0-9]|Kernel driver|Atomic|DevCtl:|ASPM|ACS"; done'
sh_ "pci sysfs" 'ls /sys/bus/pci/ 2>&1 | head; ls /sys/bus/pci/slots 2>&1 | head'
sh_ "cuda" 'ls -d /usr/local/cuda* 2>&1; /usr/local/cuda/bin/nvcc --version 2>&1 | tail -2'
sh_ "nvidia-host libs" 'ls -la /opt/nvidia-host 2>&1 | head -40'
sh_ "libcuda / nccl" 'ldconfig -p 2>/dev/null | grep -E "libcuda\.so|libnvidia-ml|libnccl" | head; ls -la /usr/lib/x86_64-linux-gnu/libcuda* 2>&1 | head'
sh_ "python" 'command -v python3; python3 --version; python3 -m pip list 2>/dev/null | grep -i -E "strata|torch|nvidia|nccl|cupy|numpy|tensorrt|vllm|sglang"'
sh_ "processes by rss" 'ps -eo pid,user,pcpu,pmem,rss,etime,args --sort=-rss | head -20'
sh_ "llm processes" 'ps -eo pid,etime,args | grep -E "strata|llama|ninfer|bench|\.py|server" | grep -v grep | head -30'
sh_ "listening ports" 'ss -ltnp 2>&1 | head -30'
sh_ "disk" 'df -h / /mnt/models-store /mnt/local-llm 2>&1'
sh_ "mounts gpu/models" 'grep -E "models-store|local-llm|nvidia" /proc/self/mountinfo | cut -c1-300'
sh_ "root dir by mtime" 'ls -lat / | head -30'
sh_ "lab dirs" 'ls -ld /ct128-* /opt/strata* 2>&1'
sh_ "lab dir contents" 'for d in /ct128-lab-*/ /ct128-tuned-lab/; do echo "## $d"; ls -lat "$d" 2>&1 | head -25; done'
sh_ "files modified today (maxdepth 3)" 'find / -xdev -maxdepth 3 -newermt "2026-12-03 00:00:00" -not -path "/proc/*" -not -path "/sys/*" -not -path "/run/*" -not -path "/dev/*" 2>/dev/null | head -80'
sh_ "strata configs" 'ls -la /root/.local/share/strata/install/ 2>&1; ls -la /root/.config/strata* 2>&1 | head'
sh_ "bash history" 'wc -l /root/.bash_history 2>&1'
run "ulimit" bash -c 'ulimit -a'
sec "END SNAPSHOT"
