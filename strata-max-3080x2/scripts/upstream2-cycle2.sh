#!/bin/bash
# upstream2-cycle2.sh — релизные заметки upstream по делу (Qwen3.8 / DFlash2 / MTP / aux) и масштаб изменений движка. Только чтение.
U=/var/lib/strata-data/strata-research-20261208/upstream; N=$U/Strata-0.2.29
S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source
echo =TIME=; date "+%T"
echo =ENGINE_DIFF_SCALE=   # файлы движка, отличающиеся между нашим базовым v0.2.23 и upstream 0.2.29
diff -rq $S/engine/src $N/engine/src 2>/dev/null | awk '{print $NF}' | sed "s#$N/##" | awk -F/ '{print $1"/"$2}' | sort | uniq -c | sort -rn | head -14
echo "src changed: $(diff -rq $S/engine/src $N/engine/src 2>/dev/null | wc -l) of $(find $N/engine/src -type f | wc -l); include changed: $(diff -rq $S/engine/include $N/engine/include 2>/dev/null | wc -l) of $(find $N/engine/include -type f | wc -l)"
for k in aux_cpus split_mtp_batch STRATA_GRAPH_PRIO STRATA_ADAPT_FETCH STRATA_SPLIT_MTP_BATCH STRATA_PREFILL_HELP; do printf "%s: 0.2.23=%s 0.2.29=%s\n" $k "$(grep -rl "$k" $S/engine 2>/dev/null | wc -l)" "$(grep -rl "$k" $N/engine 2>/dev/null | wc -l)"; done
echo =NOTES_0229=
curl -s "https://api.github.com/repos/Niko1221/Strata/releases/tags/v0.2.29" | python3 -c "
import sys,json,re
b=json.load(sys.stdin).get('body') or ''
L=b.splitlines()
on=False; n=0
for l in L:
    if l.startswith('### DFlash2 speeds') or l.startswith('### New MTP speeds'): on=True; print('##',l[:200]); n=0; continue
    if on:
        if l.startswith('#'): on=False; continue
        if l.strip(): print('  ',l.strip()[:330]); n+=1
        if n>26: on=False
print('--- Qwen3.8 lines')
n=0
for l in L:
    if re.search(r'Qwen3\.8|Flash Next|Flash-Next',l) and n<14: print('  ',l.strip()[:420]); n+=1
"
echo =NOTES_0224=
curl -s "https://api.github.com/repos/Niko1221/Strata/releases/tags/v0.2.24" | python3 -c "
import sys,json,re
b=json.load(sys.stdin).get('body') or ''
n=0
for l in b.splitlines():
    if re.search(r'Qwen3\.8|Flash Next|Flash-Next|engine 0\.1\.7|strata-engine|decode|tok/s|faster|split',l,re.I) and n<16: print('  ',l.strip()[:420]); n+=1
"
echo =NOTES_0225=
curl -s "https://api.github.com/repos/Niko1221/Strata/releases/tags/v0.2.25" | python3 -c "
import sys,json,re
b=json.load(sys.stdin).get('body') or ''
n=0
for l in b.splitlines():
    if re.search(r'Qwen3\.8|Flash Next|Flash-Next|engine 0\.1\.7|strata-engine|decode|tok/s|faster|split',l,re.I) and n<16: print('  ',l.strip()[:420]); n+=1
"
echo =ENGINE_ASSETS_0225=   # какие пакеты движка лежат в релизах 0.2.24/0.2.25
for t in v0.2.24 v0.2.25; do curl -s "https://api.github.com/repos/Niko1221/Strata/releases/tags/$t" | python3 -c "
import sys,json
d=json.load(sys.stdin)
print('$t', d.get('tag_name'), (d.get('body') or '')[:0])
for a in d.get('assets',[]):
    if 'engine' in a['name'] or 'cuda13' in a['name'] or 'linux-x86_64' in a['name']: print('   ', a['name'], a['size'])
"; done
echo =CHAIN=; grep -E "_DONE|CHAIN_|API_" /root/strata-research-20261208/chain-R2.console | tail -n 3
echo =END=; date "+%T"
