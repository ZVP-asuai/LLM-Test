# fetch-cycle5-remote.sh — выполняется на CT128 через stdin; печатает tar|base64 артефактов цикла 5 (stdout чистый)
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208; R=/var/lib/strata-data/strata-restored-20261208
cd $D
{ echo "custom engine binary sha256:"; sha256sum /var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata
  echo "prod config sha256:"; sha256sum $R/config-run.json $R/config-run-pin.json $R/config-run.json.pre-cycle5-20261209 2>&1
  echo "configs:"; sha256sum $D2/c2-*.json
  echo "scripts:"; sha256sum $D/stageQ5.py $D/chain-cycle5.sh $D/parC2.py $D/table-c2.py $D/c5-analyze.py; } > $D/c5-sha256.txt 2>&1
{ date; systemctl is-active strata-restored strata-c2; curl -s -o /dev/null -w "api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models
  systemctl cat strata-restored 2>/dev/null | grep -E "ExecStart" | cut -c1-900
  nvidia-smi --query-gpu=index,name,memory.used,temperature.gpu,power.draw,power.limit,pcie.link.gen.max,pcie.link.width.max --format=csv,noheader
  ps -eo pid,comm | grep -wE "strata|strata-host"; pgrep -fa "chain-cycle|c3-sampler|dmon|parN|parC2|c5-watch|nvidia-smi" | cut -c1-120; echo "state_end"; } > $D/c5-state.txt 2>&1
{ for r in C9 C10 C11; do [ -f c5-probes-$r.jsonl ] || continue
  for t in $(python3 -c "
import json,sys
s=set()
for l in open(sys.argv[1]):
    try: s.add(json.loads(l)['summary']['tag'].split('-',2)[1])
    except Exception: pass
print(' '.join(sorted(s)))" c5-probes-$r.jsonl); do echo "== $r-$t"; python3 table-c2.py c5-probes-$r.jsonl $r-$t 2>&1; done; done; } > $D/c5-tables.txt 2>&1
cd /
L=/tmp/c5list.$$; : > $L
for f in $D/c5-* $D/chain-C9.console $D/chain-C10.console $D/chain-C11.console $D/server-c5-*.log $D/stageQ5.py $D/stageQ5n.py $D/chain-cycle5.sh \
         $D/c5-arm-launch.sh $D/c5-arm-stop.sh $D/c5-arm-restore.sh \
         $D/parC2.py $D/table-c2.py $D/c3-sampler3.py $D2/c2-*.json $R/config-run*.json; do [ -f "$f" ] && echo "$f" >> $L; done
for f in $D/c5-q-* $D/c5-recheck; do [ -d "$f" ] && echo "$f" >> $L; done
tar czf - --transform 's#^root/strata-research-20261208/#data/#' --transform 's#^var/lib/strata-data/strata-research-20261208/#raw-configs/#' --transform 's#^var/lib/strata-data/strata-restored-20261208/#prod/#' -T $L 2>/dev/null | base64 -w0
