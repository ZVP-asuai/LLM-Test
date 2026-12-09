D=/root/strata-research-20261208
for i in $(seq 1 40); do [ -f $D/c5-q-ARM-PIN/qualityQ.jsonl ] && break; sleep 4; done
echo "NOW $(date +%T)"
cat $D/c5-q-ARM-PIN/qualityQ.jsonl 2>/dev/null | cut -c1-520
python3 - $D/c5-q-ARM-PIN/answers/needle_255k.txt $D/c5-q-C9-BASE/answers/needle_255k.txt <<'EOF'
import sys
codes=['GH-8317-VB','WD-4026-KL','SX-1568-JM']
for name,p in (('PIN',sys.argv[1]),('BASE',sys.argv[2])):
    try: t=open(p,encoding='utf-8').read()
    except FileNotFoundError: print(name,'no answer file'); continue
    vis=t.split('=== REASONING ===')
    print(name,'codes_in_whole',[c for c in codes if c in t],'sum13911','13911' in t,'vis_chars',len(vis[0])-20,'reas_chars',len(vis[1]) if len(vis)>1 else 0)
EOF
echo "-- 255k engine lines (ARM log tail)"; grep -a "261452 tokens" $R/server.log 2>/dev/null | tail -n 2 | cut -c1-330
grep -a "tokens = .* read in" /var/lib/strata-data/strata-restored-20261208/server.log | tail -n 3 | cut -c1-330
