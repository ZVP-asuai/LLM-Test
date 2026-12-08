#!/bin/bash
# fetch-cycle4-local.sh — забрать архив артефактов цикла 4 с CT128
set -uo pipefail
cd "C:/Users/WIN-TEST-AI/Documents/CT128"
B=LLM-Test-qwen38/strata-max-3080x2-cycle4
mkdir -p "$B/raw/ct128" "$B/scripts" "$B/configs" "$B/raw/host"
bash tools/ct128.sh --stdin 'bash -s' < fetch-cycle4-remote.sh > /tmp/c4all.b64 2>/tmp/c4fetch.err
tr -d '\r\n' < /tmp/c4all.b64 | base64 -d > /tmp/c4all.tgz; ls -la /tmp/c4all.tgz | awk '{print "archive bytes:", $5}'
tar xzf /tmp/c4all.tgz -C "$B/raw/ct128" && echo EXTRACT_OK
cp -f "$B"/raw/ct128/data/chain-cycle4.sh "$B"/raw/ct128/data/chain-cycle4b.sh "$B"/raw/ct128/data/c3-sampler3.py "$B"/raw/ct128/data/parC2.py "$B"/raw/ct128/data/table-c2.py "$B"/raw/ct128/data/c4-analyze.py "$B/scripts/" 2>/dev/null
cp -f fetch-cycle4-remote.sh fetch-cycle4-local.sh "$B/scripts/"
cp -f /tmp/c4-prep*.sh /tmp/c4-launch.sh /tmp/c4-up.sh /tmp/c4-rel.sh /tmp/c4-c77.sh /tmp/c4-c77x.sh /tmp/c4-c77cfg.sh /tmp/c4-wait1.sh /tmp/c4-c6.sh /tmp/c4-hc.sh /tmp/c4-st2.sh /tmp/c4-pin.sh /tmp/c4-c7.sh /tmp/c4-fin.sh /tmp/c4-an1.sh /tmp/c4-an2.sh "$B/scripts/" 2>/dev/null
cp -f c4/c4-host-sampler.sh c4/c4-host-sampler2.sh c4/c4-analyze.py c4/chain-cycle4.sh c4/chain-cycle4b.sh "$B/scripts/"
cp -f c4/c4-host-sampler.out c4/c4-host-sampler2.out c4/c4-host-siblings.out c4/c4-host-ct131.out c4/c4-host-affinity.out "$B/raw/host/"
cp -f "$B/raw/ct128/prod/config-run.json" "$B/configs/config-run.json"
cp -f "$B"/raw/ct128/raw-configs/c2-*.json "$B/configs/" 2>/dev/null
echo "stderr: $(head -c 300 /tmp/c4fetch.err)"
head -n 18 "$B/raw/ct128/data/c4-state.txt"
cat "$B/raw/ct128/data/c4-sha256.txt"
cat "$B/raw/ct128/data/c4-tables.txt"
for d in data raw-configs prod; do echo "$d: $(find "$B/raw/ct128/$d" -type f | wc -l) files, $(du -sk "$B/raw/ct128/$d" | cut -f1) KiB"; done
