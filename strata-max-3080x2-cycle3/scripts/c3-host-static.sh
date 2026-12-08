# read-only host audit: CPU frequency driver, governor, C-states, cpusets, then turbostat sampling
echo "== HOST STATIC $(date +%T)"
echo "kernel: $(uname -r) | $(pveversion 2>/dev/null | head -n 1)"
echo "cmdline: $(cat /proc/cmdline)"
echo "cpufreq driver: $(cat /sys/devices/system/cpu/cpu4/cpufreq/scaling_driver 2>/dev/null) | governor: $(cat /sys/devices/system/cpu/cpu4/cpufreq/scaling_governor 2>/dev/null) | amd_pstate: $(cat /sys/devices/system/cpu/amd_pstate/status 2>/dev/null)"
echo "cpu4 freq kHz: min $(cat /sys/devices/system/cpu/cpu4/cpufreq/scaling_min_freq 2>/dev/null) max $(cat /sys/devices/system/cpu/cpu4/cpufreq/scaling_max_freq 2>/dev/null) cpuinfo_max $(cat /sys/devices/system/cpu/cpu4/cpufreq/cpuinfo_max_freq 2>/dev/null) cur $(cat /sys/devices/system/cpu/cpu4/cpufreq/scaling_cur_freq 2>/dev/null)"
echo "cstates cpu4: $(for s in /sys/devices/system/cpu/cpu4/cpuidle/state*; do echo -n "$(cat $s/name | tr ' ' '_'):disable=$(cat $s/disable | tr -d ' \n') "; done)"
echo "cpufreq dirs: $(ls /sys/devices/system/cpu/cpu4/cpufreq/ 2>/dev/null | tr '\n' ' ')"
echo "== CT cpus"
for id in $(pct list | awk 'NR>1 && $2=="running" {print $1}'); do echo "$id $(pct config $id | grep -E '^(cpus|cores|cpuunits|cpu):' | tr '\n' ' ')"; done
echo "== CPU"; lscpu | grep -E "Model name|Socket|Thread|Core|NUMA|MHz|^CPU\(s\)"
echo "== turbostat: $(which turbostat 2>/dev/null)"
echo "== sampler (5 s x 46)"
if which turbostat >/dev/null 2>&1; then
  turbostat --quiet --interval 5 --num_iterations 46 --show CPU,Busy%,Bzy_MHz,PkgTmp,PkgWatt,CorWatt,RAMWatt 2>&1 | awk 'NR<=2 || $1 ~ /^(0|4|18|19|20|22|36|42|43|44|46|47|48|49|50|52|53|56|58|59|60|61|62|63)$/ || /PKG/'
else
  for i in $(seq 1 46); do echo "T $(date +%T) $(for c in 0 4 18 19 20 22 36 42 43 44 46 47 48 49 50 52 53 56 58 59 60 61 62 63; do echo -n "$c:$(cat /sys/devices/system/cpu/cpu$c/cpufreq/scaling_cur_freq 2>/dev/null) "; done)"; sleep 5; done
fi
