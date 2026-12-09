echo "HOST now $(date +%T)"
for i in $(seq 1 8); do pgrep -f "bash -s PIN:240 BASE:18[0]|bash -s PIN:18[0]$" >/dev/null || break
  pkill -f "bash -s PIN:240 BASE:18[0]"; pkill -f "bash -s PIN:18[0]$"; sleep 1; done
pkill -f "cut -c1-30[0]" 2>/dev/null
sleep 1
echo "-- remaining:"; pgrep -fa "bash -s PIN|c5-arm-|cut -c1-300" | cut -c1-150
echo "-- lxc-attach waiters:"; pgrep -fa "lxc-attach -n 128" | cut -c1-120
echo "HOST_KILL_DONE"
