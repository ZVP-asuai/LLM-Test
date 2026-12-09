D=/root/strata-research-20261208
cd $D
echo "LAUNCH_C9 $(date +%T)"
setsid nohup bash $D/chain-cycle5.sh C9 q BASE PIN > $D/chain-C9.console 2>&1 < /dev/null &
sleep 45
cat $D/chain-C9.console | cut -c1-300
tail -n 5 $D/server-c5-C9.log | cut -c1-200
