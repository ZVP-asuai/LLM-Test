D=/root/strata-research-20261208
PID=$(pgrep -x strata-host | head -n 1); echo "pid=$PID $(date +%T)"
grep -E "^(Rss|Pss_Anon|AnonHugePages|Shared_HugeTLB|AnonPages)" /proc/$PID/smaps_rollup 2>/dev/null | tr -s ' \n' ' '; echo
grep -E "^(VmRSS|RssAnon|RssFile|VmLck|VmPin|RssShmem)" /proc/$PID/status | tr -s ' \n' ' '; echo
echo "thp: enabled=$(cat /sys/kernel/mm/transparent_hugepage/enabled 2>/dev/null) defrag=$(cat /sys/kernel/mm/transparent_hugepage/defrag 2>/dev/null)"
echo "kernel: $(cat /proc/sys/kernel/version 2>/dev/null | cut -c1-80)"; uname -r
echo "=madvise/hugepage strings in engine"; strings /var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata | grep -iE "huge ?page|MADV_HUGE|madvise|THP|transparent" | cut -c1-220 | head -n 12
echo "=pcie-frac help"; strings /var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata | grep -iE -A4 "^ *--pcie-frac" | cut -c1-400 | head -n 14
strings /var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata | grep -E "STRATA_PCIE_(SHARE_MAX|AUTO_SPLIT|BALANCE|MIN1|START|K_RULE)|STRATA_(PARTIAL_PIN|ARENA_LOCK|PIN_GUARD|CACHE_PIN_FRAC|ARENA_PIN_GIB) " | cut -c1-330 | head -n 14
