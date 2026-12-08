# fetch-cycle3-remote.sh — выполняется на CT128 через stdin; печатает tar|base64 артефактов цикла 3
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208; R=/var/lib/strata-data/strata-restored-20261208
E=/var/lib/strata-data/ct128-lab-20261130/engines/strata-engine-0.1.73-official
LOG=$R/server.log
tail -n +6100 $LOG | grep -E "PCIe share|generated in|pool workers on|aux cpus|prompt path borrows|resident experts|free with everything|prompt chunk|hit rate|engine started|ready:|stopping|drafting:|loading the experts|experts loaded|filling the GPU|\] done:|KV streaming: [0-9]+ of" | cut -c1-300 > $D/c3-prodlog-extract.log
grep -n "the CPU pool takes" $LOG | cut -c1-330 > $D/c3-pcie-history.txt
{ for t in "c3-diag1-probes.jsonl DIAG-" "c3-diag2-probes.jsonl D2-" "c3-diag3-probes.jsonl D3-" "c3-diag5-probes.jsonl D5-" "c2-probes-C3.jsonl C3-" "c2-probes-C4.jsonl C4-"; do set -- $t; echo "== $1"; python3 $D/table-c2.py $D/$1 "$2" 2>&1; done; } > $D/c3-tables.txt 2>&1
{ echo "official engine 0.1.73 binary sha256:"; sha256sum $E/strata; echo "custom engine binary sha256:"; sha256sum /var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata; echo "prod config sha256:"; sha256sum $R/config-run.json $R/config-run.json.pre-c2-20261208; } > $D/c3-sha256.txt
{ date; systemctl is-active strata-restored strata-c2; curl -s -o /dev/null -w "api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models; nvidia-smi --query-gpu=index,name,memory.used,temperature.gpu,power.draw,power.limit,pcie.link.gen.max,pcie.link.width.max --format=csv,noheader; ps -eo pid,comm | grep -wE "strata|strata-host"; pgrep -fa "chain-cycle|wd-ext|c3-sampler|parN|parC2|handover" | cut -c1-120; echo "state_end"; } > $D/c3-state.txt 2>&1
cd /
L=/tmp/c3list.$$; : > $L
for f in $D/c3-* $D/c2-probes-C3.jsonl $D/c2-probes-C4.jsonl $D/server-c2-C3.log $D/server-c2-C4.log $D/chain-C3.console $D/chain-C4.console $D/c2-temp-C3.log $D/c2-temp-C4.log $D/c2-run-C3.log $D/c2-run-C4.log $D/c2-vram-C3-OFF73.txt $D/c2-vram-C4-BASE.txt $D/c2-vram-C4-PF15.txt $D/c2-notes.txt $D2/c2-OFF73.json $D2/c2-PF15.json $D2/c2-BASE.json $R/config-run.json; do [ -f "$f" ] && echo "$f" >> $L; done
tar czf - --transform 's#^root/strata-research-20261208/#data/#' --transform 's#^var/lib/strata-data/strata-research-20261208/#raw-configs/#' --transform 's#^var/lib/strata-data/strata-restored-20261208/#prod/#' -T $L 2>/dev/null | base64
