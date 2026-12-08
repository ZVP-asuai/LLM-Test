# read-only (host): per-CPU busy on the lab's 24 logical CPUs incl. other tenants; top CPU threads; memory
CPUS="0 4 18 19 20 22 36 42 43 44 46 47 48 49 50 52 53 56 58 59 60 61 62 63"
busy() { cat /proc/stat > /tmp/c3s1.$$; sleep 1; awk -v cpus=" $CPUS " 'NR==FNR{ if ($1 ~ /^cpu[0-9]+$/) for(i=2;i<=NF;i++) a[$1,i]=$i; next }
  $1 ~ /^cpu[0-9]+$/ { t=0; for(i=2;i<=NF;i++) t+=$i-a[$1,i]; if (t>0) { b=100*(t-($5-a[$1,5])-($6-a[$1,6]))/t; n=substr($1,4); if (b>=5 && index(cpus," " n " ")) printf "%s:%d ", n, b } }' /tmp/c3s1.$$ /proc/stat; rm -f /tmp/c3s1.$$; }
for i in $(seq 1 46); do
  h=$(busy); echo "T $(date +%T) hostcpu: $h"
  top -H -b -n 2 -d 4 -w 220 | awk '/^top -/{n++} n==2 && /^[ ]*[0-9]+/' | head -n 12 | awk '{c=$12; printf "%s(%s)=%s%%; ", c, $1, $9}'; echo
  grep -E "MemAvailable|^Cached" /proc/meminfo | tr -s ' \n' ' '; echo
done
