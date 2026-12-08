date +%T
echo "== upstream dir"; ls -la /var/lib/strata-data/strata-research-20261208/upstream 2>/dev/null | head -20
echo "== control 0.1.77 anywhere"; ls -d /var/lib/strata-data/ct128-lab-20261130/engines/* /root/*control* /root/strata-research-20261208/*control* /var/lib/strata-data/*control* 2>/dev/null
echo "== chain tail"; tail -n 4 /root/strata-research-20261208/chain-C5.console | cut -c1-300
