#!/bin/bash
# peek_build.sh — почему конфигурация не смогла создать служебный каталог; как это сделано в рецепте REF-0
S=/var/lib/strata-data/ct128-lab-20261204/stage2
Q=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223
date +%H:%M:%S
ls -ld "$S" "$S/s2-stock" "$S/s2-stock/source" "$S/prebuilt-engine-0.1.73" "$Q" 2>&1
id strata
ls -la "$Q" | head -n 40
echo "--- original build script"
find "$Q" -maxdepth 2 -name 'build-script*' | head
for f in $(find "$Q" -maxdepth 2 -name 'build-script*' | head -n 2); do echo "== $f"; cat "$f" | head -n 80; done
