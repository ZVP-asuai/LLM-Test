#!/bin/bash
# upstream-cycle2.sh — что изменилось в upstream 0.2.24..0.2.29 и какие наши патчи там уже есть. Только чтение (кроме каталога upstream/).
U=/var/lib/strata-data/strata-research-20261208/upstream; mkdir -p $U; cd $U
S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source
echo =TIME=; date "+%T"
echo =TARBALL=
curl -sL -m 150 -o v0.2.29.tar.gz https://github.com/Niko1221/Strata/archive/refs/tags/v0.2.29.tar.gz; ls -la v0.2.29.tar.gz
tar xzf v0.2.29.tar.gz 2>&1 | tail -2
N=$(ls -d Strata-0.2.29* 2>/dev/null | head -1); echo N=$N; ls $N | head -30; ls $N/engine 2>&1 | head
echo =REL_NOTES=
for t in v0.2.24 v0.2.25 v0.2.26 v0.2.27 v0.2.28 v0.2.29; do
  echo "## $t"
  curl -s "https://api.github.com/repos/Niko1221/Strata/releases/tags/$t" | python3 -c "
import sys,json,re
d=json.load(sys.stdin); b=d.get('body') or ''
print('len',len(b))
keys=[r'aux',r'DFlash2|MTP',r'3080|Ampere|SM ?86|sm_86',r'layer split|two GPUs|2 GPUs|multi-GPU',r'prefill',r'engine 0\.1\.\d+']
for k in keys:
    ms=[l.strip() for l in b.splitlines() if re.search(k,l,re.I)]
    print(' ['+k+']', len(ms))
    for l in ms[:5]: print('   ', l[:270])
"
done
echo =OUR_PATCH_IDENTS=
git -c safe.directory='*' -C $S diff --stat | tail -10
echo =IN_UPSTREAM=   # число файлов с идентификатором: наш исходник / upstream 0.2.29
for k in $(git -c safe.directory='*' -C $S diff | grep '^+' | grep -o 'STRATA_[A-Z0-9_]*' | sort -u); do printf "%s: local=%s upstream=%s\n" $k "$(grep -rl "$k" $S/engine --include=*.cpp --include=*.hpp --include=*.cu 2>/dev/null | wc -l)" "$(grep -rl "$k" $N/engine --include=*.cpp --include=*.hpp --include=*.cu 2>/dev/null | wc -l)"; done
echo =CHAIN=; tail -n 6 /root/strata-research-20261208/chain-R1.console | cut -c1-300
echo =END=; date "+%T"
