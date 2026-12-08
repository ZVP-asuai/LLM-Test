D=/root/strata-research-20261208; cd $D
echo "=C3 OFF73 MINI probes"; python3 $D/table-c2.py $D/c2-probes-C3.jsonl "C3-" 
echo "=BASE reference (cycle2, same MINI/DET prompts: s1,s2 short; 8k)"; for r in R2 R4 R5 R6 R7; do python3 $D/table-c2.py $D/c2-probes-$r.jsonl "$r-" 2>/dev/null | grep -E "\-s[12] |\-8k-r[12] " | tr '\n' '|'; echo; done
echo "=C3 engine lines"; SL=$D/server-c2-C3.log; wc -l < $SL
grep -E "the CPU pool takes|pool workers on|prompt path borrows|resident experts|free with everything|prompt chunk|hit rate" $SL | cut -c1-330 | awk '!seen[substr($0,1,40)]++' | tail -n 14
echo "=C3 generated lines"; grep -E "generated in" $SL | tail -n 6 | cut -c1-260
echo "=C3 sampler (active rows: pool rt>300)"; awk -F' \| ' '{split($2,h," "); hr=h[3]; split($4,p," "); pr=p[3]; pd=p[4]; if (pr+0>300) print substr($1,1,12), hr, pr, pd, p[6]}' $D/c3-diag4-sampler.txt | tr '\n' ';' | cut -c1-1800; echo; head -n 3 $D/c3-diag4-sampler.err
echo "=PROD log: last 'generated in' lines around D3-13..15 (D3-14 = dip)"; LOG=/var/lib/strata-data/strata-restored-20261208/server.log
grep -nE "generated in|KV streaming|pool takes" $LOG | tail -n 60 | cut -c1-250 | grep -n "" | sed -n '20,50p'
echo "=D3 probes 12..16 detail"; python3 - <<'PY'
import json
for l in open('/root/strata-research-20261208/c3-diag3-probes.jsonl'):
    r=json.loads(l)
    if r.get('tag','') in ('D3-01','D3-12','D3-13','D3-14','D3-15','D3-16'):
        print({k:(round(v,3) if isinstance(v,float) else v) for k,v in r.items() if not isinstance(v,(list,dict))})
PY
echo "=engine flags mentioning pool/pcie/pin/mlock"; B=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata
strings $B | grep -E "^ *--[a-z0-9-]*(pool|pcie|pin|lock|cache|resident|fetch|prefetch)[a-z0-9-]*" | sort -u | cut -c1-200 | head -n 30
strings $B | grep -E "^STRATA_[A-Z0-9_]*(POOL|PCIE|PIN|LOCK|CACHE|RESID|FETCH|EXPERT)[A-Z0-9_]*" | sort -u | tr '\n' ' ' | cut -c1-1500; echo
echo "=state"; systemctl is-active strata-restored strata-c2; curl -s -o /dev/null -w "api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models; date +%T
