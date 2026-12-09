D=/root/strata-research-20261208
echo "NOW $(date +%T)"
head -n 3 $D/c5-analyze.py | cut -c1-200; grep -n "argv\|glob\|sampler\|probes-" $D/c5-analyze.py | cut -c1-160 | head -20
ls -la $D/c5-host-sampler.out 2>/dev/null
echo "== armed state"; systemctl is-active strata-c2 strata-restored 2>&1 | tr '\n' ' '; echo
ls -la --time-style=+%T $D/c5-q-ARM-PIN/ 2>/dev/null | tail -n 4
cat $D/c5-q-ARM-PIN/qualityQ.jsonl 2>/dev/null | cut -c1-420
python3 - <<'EOF'
import json
try:
    n=0
    for l in open('/root/strata-research-20261208/c5-probes-ARM.jsonl'):
        try:
            s=json.loads(l).get('summary',{}); n+=1
            print(s.get('tag'), s.get('agg_decode_correct_tok_s'), s.get('total_tokens'), s.get('finishes'))
        except Exception as e: print('bad', str(e)[:60])
    print('arm probes:', n)
except FileNotFoundError: print('no ARM probes yet')
EOF
tail -n 1 $D/c5-temp-ARM.log
