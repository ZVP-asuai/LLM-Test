#!/bin/bash
# fetch-cycle5-local.sh — забрать архив артефактов цикла 5 с CT128
set -uo pipefail
cd "C:/Users/WIN-TEST-AI/Documents/CT128"
B=LLM-Test-qwen38/strata-max-3080x2-cycle5
mkdir -p "$B/raw/ct128" "$B/scripts" "$B/configs" "$B/raw/host"
bash tools/ct128.sh --stdin 'bash -s' < fetch-cycle5-remote.sh > /tmp/c5all.b64 2>/tmp/c5fetch.err
tr -d '\r\n' < /tmp/c5all.b64 | base64 -d > /tmp/c5all.tgz; ls -la /tmp/c5all.tgz | awk '{print "archive bytes:", $5}'
tar xzf /tmp/c5all.tgz -C "$B/raw/ct128" && echo EXTRACT_OK
cp -f "$B"/raw/ct128/data/chain-cycle5.sh "$B"/raw/ct128/data/stageQ5.py "$B"/raw/ct128/data/parC2.py "$B"/raw/ct128/data/table-c2.py "$B"/raw/ct128/data/c5-analyze.py "$B"/raw/ct128/data/c3-sampler3.py "$B/scripts/" 2>/dev/null
cp -f c5/*.sh c5/*.py "$B/scripts/" 2>/dev/null
cp -f fetch-cycle5-remote.sh fetch-cycle5-local.sh "$B/scripts/"
cp -f c5/c5-host-sampler.out c5/c5-host-sampler2.out c5/c5-armed-host*.out c5/c5-armed-host*.err "$B/raw/host/" 2>/dev/null
cp -f c4/c4-host-sampler2.sh "$B/scripts/"
# configs прода: после цикла 5 config-run.json = PIN; исходный — config-run.json.pre-cycle5-20261209 (BASE)
cp -f "$B"/raw/ct128/prod/config-run.json "$B/configs/prod-config-run.json" 2>/dev/null
cp -f "$B"/raw/ct128/prod/config-run.json.pre-cycle5-20261209 "$B/configs/prod-config-run.pre-cycle5-20261209.json" 2>/dev/null
cp -f "$B"/raw/ct128/prod/config-run-pin.json "$B/configs/prod-config-run-pin.json" 2>/dev/null
cp -f "$B"/raw/ct128/raw-configs/c2-*.json "$B/configs/" 2>/dev/null
sha256sum "$B"/configs/*.json | sed 's#.*/configs/##' | cut -c1-100
echo "stderr: $(head -c 300 /tmp/c5fetch.err)"
cat "$B/raw/ct128/data/c5-sha256.txt" | cut -c1-110
cat "$B/raw/ct128/data/c5-tables.txt"
for d in data raw-configs prod; do echo "$d: $(find "$B/raw/ct128/$d" -type f | wc -l) files, $(du -sk "$B/raw/ct128/$d" | cut -f1) KiB"; done
