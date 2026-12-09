D=/root/strata-research-20261208; R=/var/lib/strata-data/strata-restored-20261208
echo "##### PIN console tail"; tail -n 3 $D/c5-q-C9-PIN.console | cut -c1-700
echo "##### chain console after BASE_DONE"; sed -n '/C9-BASE_DONE/,$p' $D/chain-C9.console | cut -c1-460
echo "##### c5-run-C9.log tail (PIN part)"; tail -n 12 $D/c5-run-C9.log | cut -c1-500
echo "##### engine log PIN (c5-log-C9-PIN.txt) tail"; tail -n 14 $D/c5-log-C9-PIN.txt | cut -c1-440
echo "##### server-c5-C9.log errors"; grep -a -n -i -E "error|exception|traceback|out of memory|failed|too long|context" $D/server-c5-C9.log | tail -n 12 | cut -c1-400
echo "##### ARM driver state"; systemctl is-active strata-c2 strata-restored 2>&1; ls $D/c5-probes-ARM.jsonl 2>/dev/null
