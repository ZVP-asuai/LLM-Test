echo "HOST now $(date +%T)"
echo "-- drivers before:"; pgrep -fa "bash -s PIN|bash -s BASE|c5-arm-" | cut -c1-150
# v2 (tag PIN:300:255k) — остановить; v1 (PIN:240 BASE:180) оставить работать
for i in $(seq 1 10); do pgrep -f "bash -s PIN:300:255[k]" >/dev/null || break; pkill -f "bash -s PIN:300:255[k]"; sleep 1; done
sleep 1
echo "-- drivers after:"; pgrep -fa "bash -s PIN|bash -s BASE|c5-arm-|parC2" | cut -c1-170
echo "HOST_FIX_DONE"
