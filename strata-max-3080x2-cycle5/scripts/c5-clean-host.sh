echo "HOST now $(date +%T)"
pkill -f "c5-armed-host.s[h]" 2>/dev/null
sleep 1
for i in $(seq 1 10); do pgrep -f "pct exec 128 -- bash /root/strata-research-20261208/c5-arm" >/dev/null || break; pkill -f "pct exec 128 -- bash /root/strata-research-20261208/c5-ar[m]"; sleep 1; done
pgrep -fa "c5-arm" | cut -c1-160
echo "HOST cleaned"
