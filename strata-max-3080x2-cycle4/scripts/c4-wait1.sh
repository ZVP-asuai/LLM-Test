D=/root/strata-research-20261208
sed -i 's/\r$//' $D/chain-cycle4b.sh; bash -n $D/chain-cycle4b.sh && echo SYNTAX_OK
for i in $(seq 1 40); do grep -q "C5-BASE_DONE" $D/chain-C5.console && break; sleep 5; done
date +%T
sed -n '/^--- C5-BASE/,/^=== C5-BASE_DONE/p' $D/chain-C5.console | cut -c1-460
