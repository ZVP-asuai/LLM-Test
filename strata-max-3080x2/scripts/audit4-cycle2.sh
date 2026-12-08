#!/bin/bash
# audit4-cycle2.sh — привязка потоков, формат запроса сервер->движок, help по MTP, прошлый aux-этап, релизы upstream. Только чтение.
S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source
R=/var/lib/strata-data/strata-restored-20261208
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
echo =TIME=; date "+%T"
echo =POOL_PIN=; N=$(awk '/engine started/{n=NR} END{print n}' $R/server.log); tail -n +$N $R/server.log | grep -iE "pinned|pins |pool:|workers|aux cpus|host thread" | cut -c1-300 | head -14
echo =THREADS_NOW=; P=$(pgrep -f strata-host | head -1); echo pid=$P
for t in /proc/$P/task/*; do printf "%s|%s|%s\n" "$(cat $t/comm 2>/dev/null)" "$(taskset -p $(basename $t) 2>/dev/null | awk '{print $NF}')" "$(ps -o pcpu=,csw= -L -p $(basename $t) 2>/dev/null | tr -s ' ')"; done | sort | head -70
echo =SERVER_TEMP=; grep -n "temperature\|top_p\|def engine_line\|def _line\|GEN \|BGEN" $C/serve/server.py | cut -c1-210 | head -40
echo =HELP_MTP=; grep -n -A5 -- "--mtp " /tmp/strata-help-cycle2.txt | cut -c1-330 | head -24
echo =HELP_SPEC=; grep -n -A3 -- "--draft-mtp-spec\|--draft-mtp-min-p\|--draft-rule\|--spec " /tmp/strata-help-cycle2.txt | cut -c1-330 | head -30
echo =PARN=; cat /root/strata-phase2-20261208/parN.py
echo =AUX_PHASE=; D=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/phase2-worker-aux-placement; ls $D | head -20; cat $D/summary.json 2>/dev/null | cut -c1-1500 | head -40
echo =REL=; curl -s "https://api.github.com/repos/Niko1221/Strata/releases?per_page=8" | python3 -c "
import sys,json
d=json.load(sys.stdin)
if not isinstance(d,list): print(d)
else:
    for r in d:
        print(r.get('tag_name'), r.get('published_at'), (r.get('name') or '')[:80])
        print('  assets:', [(a['name'], a['size']) for a in r.get('assets',[])][:14])
"
echo =END=; date "+%T"
