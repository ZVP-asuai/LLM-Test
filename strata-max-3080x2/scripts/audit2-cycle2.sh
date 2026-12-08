#!/bin/bash
# audit2-cycle2.sh — целевой аудит: флаги в исходниках, help, статистика экспертов, upstream. Только чтение.
S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy
R=/var/lib/strata-data/strata-restored-20261208
echo =TIME=; date "+%T"
echo =BUILD_LIBS=; ls -la $S/build/ | head -20
echo =PATCHES=; cat $S/patches.sha256; head -25 $S/equal-tail.patch
echo =GIT_REMOTE=; git -c safe.directory='*' -C $S/source remote get-url origin 2>&1
echo =GIT_LOCAL=; git -c safe.directory='*' -C $S/source log --oneline -4 2>&1; git -c safe.directory='*' -C $S/source describe --tags --always 2>&1
echo =GIT_DIRTY=; git -c safe.directory='*' -C $S/source status --short 2>&1 | head -15
echo =FLAGS=
for k in STRATA_SM86_PERF STRATA_PREFILL_EQUAL STRATA_PREFILL_HELP STRATA_SPLIT_MTP_BATCH STRATA_PEER_NO_P2P STRATA_ADAPT_FETCH STRATA_READ_AHEAD STRATA_ROUTE_RESIDENT STRATA_GRAPH_PRIO; do
  f=$(grep -rln "$k" $S/source/engine --include=*.cu --include=*.cpp --include=*.hpp --include=*.h --include=*.cuh 2>/dev/null | sed "s#$S/source/##" | head -3 | tr '\n' ' ')
  n=$(grep -rn "$k" $S/source/engine --include=*.cu --include=*.cpp --include=*.hpp --include=*.h --include=*.cuh 2>/dev/null | wc -l)
  echo "$k: $n [$f]"
done
echo =AUX_CPUS_SRC=; grep -rn "aux-cpus\|aux_cpus" $S/source/engine --include=*.cpp --include=*.cu 2>/dev/null | sed "s#$S/source/##" | head -12
echo =PREFILL_SRC=; grep -rn '"--prefill\|prefill auto\|auto:' $S/source/engine/generate.cpp 2>/dev/null | head -12
echo =HELP_SAVE=; $S/build/strata --help > /tmp/strata-help-cycle2.txt 2>&1; wc -l < /tmp/strata-help-cycle2.txt
echo =HELP_AUX=; grep -n -A6 "aux-cpus" /tmp/strata-help-cycle2.txt | head -24
echo =HELP_PREFILL=; grep -n -A8 -- "--prefill" /tmp/strata-help-cycle2.txt | head -30
echo =HELP_EXPERT=; grep -n -A8 -- "--expert-cache" /tmp/strata-help-cycle2.txt | head -24
echo =HELP_DRAFT=; grep -n -A10 -- "--draft " /tmp/strata-help-cycle2.txt | head -30
echo =COMPONENTS=; ls /opt/strata-0221/.local/share/strata/components/ 2>&1 | head; ls /opt/strata-0221/.local/share/strata/components/*/ 2>&1 | head -40
echo =AUTONOMOUS_LAB=; ls -la /var/lib/strata-data/ct128-autonomous-lab/ 2>&1 | head -20
echo =SERVER_LAST_START=; N=$(awk '/engine started/{n=NR} END{print n}' $R/server.log); echo line=$N total=$(wc -l < $R/server.log)
tail -n +$N $R/server.log | grep -iE "resident|experts|vram|hit|prefetch|fetch|spare|pool|PCIe|graph|kv|elastic|cache|layer|split|W |watt" | cut -c1-260 | head -60
echo =GH_RELEASES=
URL=$(git -c safe.directory='*' -C $S/source remote get-url origin 2>/dev/null)
SLUG=$(echo "$URL" | sed -E 's#(git@github.com:|https://github.com/)##; s#\.git$##')
echo SLUG=$SLUG
curl -s "https://api.github.com/repos/$SLUG/releases?per_page=6" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d) if not isinstance(d,list) else [print(r.get('tag_name'), r.get('published_at'), (r.get('name') or '')[:70]) for r in d]"
echo =GH_COMMITS=
curl -s "https://api.github.com/repos/$SLUG/commits?per_page=8" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d) if not isinstance(d,list) else [print(c['sha'][:9], c['commit']['author']['date'], c['commit']['message'].splitlines()[0][:110]) for c in d]"
echo =END=; date "+%T"
