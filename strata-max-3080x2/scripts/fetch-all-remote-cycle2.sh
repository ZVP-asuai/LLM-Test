#!/bin/bash
# fetch-all-remote.sh — выполняется на CT128 через stdin; печатает tar|base64 всех артефактов цикла 2.
# Каталоги в архиве: data/ (опыт), raw-configs/ (конфиги вариантов), prod/ (прод-конфиги), build/ (исходная сборка).
D=/root/strata-research-20261208
D2=/var/lib/strata-data/strata-research-20261208
R=/var/lib/strata-data/strata-restored-20261208
S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy
# выдержка из общего лога Control за время цикла (прод и тестовые экземпляры пишут в один файл)
tail -n +4018 "$R/server.log" > "$D/c2-prodlog-full.log"
tail -n +4018 "$R/server.log" | grep -E "engine started|aux cpus|pool workers on|prompt chunk|prompt path borrows|resident experts|VRAM free with everything|after the expert cache was written|decode expert cache hit rate|KV streaming:|drafting:|DFlash2 drafter|MTP|PCIe|GRAPH_PRIO|\] done:|ready:|stopping|stopped" | cut -c1-600 | head -n 1600 > "$D/c2-prodlog-extract.log"
python3 "$D/analyze-c2.py" "$D"/c2-probes-R*.jsonl > "$D/c2-analysis-all.txt" 2>&1
cd /
tar czf - \
  --transform 's#^root/strata-research-20261208/#data/#' \
  --transform 's#^var/lib/strata-data/strata-research-20261208/#raw-configs/#' \
  --transform 's#^var/lib/strata-data/strata-restored-20261208/#prod/#' \
  --transform 's#^var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/#build/#' \
  root/strata-research-20261208/*.sh root/strata-research-20261208/*.py root/strata-research-20261208/*.jsonl \
  root/strata-research-20261208/*.log root/strata-research-20261208/*.console root/strata-research-20261208/c2-*.txt \
  root/strata-research-20261208/c2-*.diff root/strata-research-20261208/c2-*.json root/strata-research-20261208/stageq2 \
  var/lib/strata-data/strata-research-20261208/c2-*.json \
  var/lib/strata-data/strata-research-20261208/upstream/SHA256SUMS-v0.2.25.txt var/lib/strata-data/strata-research-20261208/upstream/dl.log \
  var/lib/strata-data/strata-restored-20261208/config-run.json \
  var/lib/strata-data/strata-restored-20261208/config-run.json.pre-c2-20261208 \
  var/lib/strata-data/strata-restored-20261208/config-run.json.pre-gpab-20261208 \
  var/lib/strata-data/strata-restored-20261208/config-run.json.aux-c2-20261208 \
  var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/binary.sha256 \
  var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/patches.sha256 \
  var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/equal-tail.patch \
  var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/foresight-retry.patch \
  var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/staging.patch \
  var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/pr7015.diff \
  var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/ldd.txt \
  var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build.log 2>/dev/null | base64
