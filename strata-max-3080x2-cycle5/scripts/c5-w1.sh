D=/root/strata-research-20261208
for i in $(seq 1 56); do grep -aq "=== C9-BASE_DONE" $D/chain-C9.console && break; sleep 5; done
echo "NOW $(date +%T)"
grep -aE "^=== |^--- |^API_|^STAGEQ5|^DEADLINE|^THERMAL|MISSING" $D/chain-C9.console | cut -c1-200
tail -n 3 $D/c5-q-C9-BASE.console | cut -c1-430
tail -n 8 $D/c5-run-C9.log | cut -c1-200
tail -n 1 $D/c5-temp-C9.log
