D=/root/strata-research-20261208
echo "NOW $(date +%T)"; systemctl is-active strata-c2 strata-restored 2>&1 | tr '\n' ' '; echo
echo "-- units"; systemctl list-units --all 2>/dev/null | grep -i strata | cut -c1-200
systemctl status strata-c2 --no-pager 2>&1 | head -n 14 | cut -c1-220
echo "-- files"; ls -la --time-style=+%T $D/ | grep -E "c5-(log-ARM|probes-ARM|arm)|wd5-ARM|n0-ARM|server-c5-ARM|c5-temp-ARM" | awk '{print $6, $5, $7}'
echo "-- c5-log-ARM-PIN.txt"; cat $D/c5-log-ARM-PIN.txt 2>/dev/null | cut -c1-250 | tail -n 8
echo "-- server-c5-ARM.log lines: $(wc -l < $D/server-c5-ARM.log)"; grep -a -n "ready:\|engine started\|Traceback\|Error\|error" $D/server-c5-ARM.log | cut -c1-220 | tail -n 12
echo "-- procs"; ps -eo pid,etime,comm,args | grep -E "serve.server|parC2|stageQ|arm-" | grep -v grep | cut -c1-200
echo "-- cron/other starters"; ls -la /tmp/c5-* 2>/dev/null | head
