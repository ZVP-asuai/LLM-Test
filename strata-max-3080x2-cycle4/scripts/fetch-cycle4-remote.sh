# fetch-cycle4-remote.sh — выполняется на CT128 через stdin; печатает tar|base64 артефактов цикла 4
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208; R=/var/lib/strata-data/strata-restored-20261208
C77=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.77-linux-x86_64
LOG=$R/server.log
cd $D
grep -n "the CPU pool takes" $LOG | cut -c1-330 > $D/c4-pcie-history.txt
grep -an "diag-pool" $LOG | cut -c1-440 > $D/c4-diagpool-history.txt
{ for r in C5 C6 C7; do [ -f c4-probes-$r.jsonl ] || continue
  for t in $(python3 -c "
import json,sys
s=set()
for l in open(sys.argv[1]):
    try: s.add(json.loads(l)['summary']['tag'].split('-',2)[1])
    except Exception: pass
print(' '.join(sorted(s)))" c4-probes-$r.jsonl); do echo "== $r-$t"; python3 table-c2.py c4-probes-$r.jsonl $r-$t 2>&1; done; done; } > $D/c4-tables.txt 2>&1
{ echo "custom engine binary sha256:"; sha256sum /var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata; echo "control 0.1.77 tarball:"; sha256sum $D2/upstream/strata-control-0.1.77-linux-x86_64.tar.gz; echo "prod config sha256:"; sha256sum $R/config-run.json $D/c4-config-run-snapshot.json; echo "variant configs:"; sha256sum $D2/c2-*.json; } > $D/c4-sha256.txt 2>&1
{ date; systemctl is-active strata-restored strata-c2; curl -s -o /dev/null -w "api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models; nvidia-smi --query-gpu=index,name,memory.used,temperature.gpu,power.draw,power.limit,pcie.link.gen.max,pcie.link.width.max --format=csv,noheader; ps -eo pid,comm | grep -wE "strata|strata-host"; pgrep -fa "chain-cycle|c3-sampler|dmon|parN|parC2|c4-watch|nvidia-smi" | cut -c1-120; echo "state_end"; } > $D/c4-state.txt 2>&1
cp -f $C77/BUNDLE.json $D/c4-control077-BUNDLE.json 2>/dev/null; { cp -f $C77/COMMIT /dev/stdin; echo; cat $C77/VERSION; } > $D/c4-control077-COMMIT.txt 2>&1
cd /
L=/tmp/c4list.$$; : > $L
for f in $D/c4-* $D/chain-C5.console $D/chain-C6.console $D/chain-C7.console $D/server-c2-C7.log $D/c4-fin.sh $D/oldplan-* $D/c4-watch-c5.sh $D/c4-watch-c5b.sh $D/c4-watch-c5b.log $D/c4-launch.sh $D/server-c2-C5.log $D/server-c2-C6.log $D/c3-sampler3.py $D/parC2.py $D/table-c2.py $D/chain-cycle4.sh $D/chain-cycle4b.sh $D2/c2-* $R/config-run.json; do [ -f "$f" ] && echo "$f" >> $L; done
tar czf - --transform 's#^root/strata-research-20261208/#data/#' --transform 's#^var/lib/strata-data/strata-research-20261208/#raw-configs/#' --transform 's#^var/lib/strata-data/strata-restored-20261208/#prod/#' -T $L 2>/dev/null | base64
