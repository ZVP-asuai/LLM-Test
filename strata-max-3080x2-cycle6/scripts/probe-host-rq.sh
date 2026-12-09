# только чтение: кто стоит в очереди/выполняется на процессорах 56, 58, 59 (3 с, шаг 0.1 с) — /proc/sched_debug
echo "now $(date +%T)"; ls /proc/sched_debug >/dev/null 2>&1 || { echo "no sched_debug"; exit 0; }
for i in $(seq 1 30); do awk '/^cpu#/{split($1,a,","); c=a[1]} /curr->pid/{p=$3+0; if (c=="cpu#56"||c=="cpu#58"||c=="cpu#59") print c, p}' /proc/sched_debug; sleep 0.1; done > /tmp/.c6-rq.txt
sort /tmp/.c6-rq.txt | uniq -c | sort -rn | head -n 14 > /tmp/.c6-rq-top.txt; rm -f /tmp/.c6-rq.txt
while read n c p; do echo "$n $c pid=$p $(cat /proc/$p/comm 2>/dev/null) | $(tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | cut -c1-90)"; done < /tmp/.c6-rq-top.txt; rm -f /tmp/.c6-rq-top.txt
