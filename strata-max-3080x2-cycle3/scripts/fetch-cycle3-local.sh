#!/bin/bash
# fetch-cycle3-local.sh — забрать архив артефактов цикла 3 с CT128
set -uo pipefail
cd "C:/Users/WIN-TEST-AI/Documents/CT128"
B=LLM-Test-qwen38/strata-max-3080x2-cycle3
mkdir -p "$B/raw/ct128" "$B/scripts" "$B/configs" "$B/raw/host"
bash tools/ct128.sh --stdin 'bash -s' < fetch-cycle3-remote.sh > /tmp/c3all.b64 2>/tmp/c3fetch.err
tr -d '\r\n' < /tmp/c3all.b64 | base64 -d > /tmp/c3all.tgz; ls -la /tmp/c3all.tgz | awk '{print "archive bytes:", $5}'
tar xzf /tmp/c3all.tgz -C "$B/raw/ct128" && echo EXTRACT_OK
cp -f "$B"/raw/ct128/data/*.py "$B/scripts/" 2>/dev/null; cp -f /tmp/c3-diag1.sh /tmp/c3-diag2.sh /tmp/c3-diag3.sh /tmp/c3-diag5.sh /tmp/c3-off73.sh /tmp/c3-c4.sh /tmp/c3-res.sh /tmp/c3-host-static.sh /tmp/c3-host-ctcpu.sh /tmp/c3-host-mem.sh /tmp/c3-host-cpu2.sh /tmp/c3-host-cpu3.sh /tmp/c3-pciehist.sh /tmp/c3-thp.sh "$B/scripts/" 2>/dev/null
cp -f fetch-cycle3-remote.sh fetch-cycle3-local.sh "$B/scripts/"
cp -f /tmp/c3-host-static.out "$B/raw/host/c3-host-static.out"; cp -f /tmp/c3-host-ctcpu.out "$B/raw/host/c3-host-ctcpu.out"; cp -f /tmp/c3-host-mem.out "$B/raw/host/c3-host-mem.out"; cp -f /tmp/c3-host-cpu2.out "$B/raw/host/c3-host-cpu2-broken.out"; cp -f /tmp/c3-host-cpu3.out "$B/raw/host/c3-host-cpu3.out"; cp -f /tmp/c3-host-cpu4.out "$B/raw/host/c3-host-cpu4.out"
cp -f "$B/raw/ct128/prod/config-run.json" "$B/configs/config-run.json"; cp -f "$B/raw/ct128/raw-configs/c2-OFF73.json" "$B/configs/config-run.off73.json"; cp -f "$B/raw/ct128/raw-configs/c2-PF15.json" "$B/configs/config-run.pf15.json"
cp -f "LLM-Test-qwen38/strata-max-3080x2/scripts/chain-cycle2c.sh" "LLM-Test-qwen38/strata-max-3080x2/scripts/parC2.py" "LLM-Test-qwen38/strata-max-3080x2/scripts/table-c2.py" "$B/scripts/" 2>/dev/null
echo "stderr: $(head -c 300 /tmp/c3fetch.err)"
cat "$B/raw/ct128/data/c3-state.txt" | head -n 16
cat "$B/raw/ct128/data/c3-sha256.txt"
cat "$B/raw/ct128/data/c3-tables.txt"
echo "=C4 PCIe/generated"; grep -E "PCIe share|generated in" "$B/raw/ct128/data/c3-prodlog-extract.log" | tail -n 26 | cut -c1-210
for d in data raw-configs prod; do echo "$d: $(find "$B/raw/ct128/$d" -type f | wc -l) files, $(du -sk "$B/raw/ct128/$d" | cut -f1) KiB"; done
