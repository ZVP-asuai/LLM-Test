D=/root/strata-research-20261208
echo "##### NOW $(date +%T)"
echo "##### units"; systemctl is-active strata-c2 strata-restored 2>&1 | tr '\n' ' '; curl -s -m 5 -o /dev/null -w " api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models
echo "##### quality table"; python3 $D/c5-quality-table.py 2>&1 | cut -c1-420
echo "##### needle engine stats (C9)"; for T in BASE PIN; do echo "== $T"; grep -aE "prompt (65865|196938|261452) tokens" $D/c5-log-C9-$T.txt | cut -c1-260; done
echo "== PIN retry 255k"; grep -aE "prompt 261452 tokens" /var/lib/strata-data/strata-restored-20261208/server.log | tail -n 3 | cut -c1-260
echo "##### pool/pcie lines"; for T in BASE PIN; do echo "== $T"; grep -aE "pool workers on logical|PCIe share: the CPU pool" $D/c5-log-C9-$T.txt | sort -u | cut -c1-300 | tail -n 4; done
echo "##### armed probes"; python3 - <<'EOF'
import json
for l in open('/root/strata-research-20261208/c5-probes-ARM.jsonl'):
    try:
        s=json.loads(l).get('summary',{})
        if s.get('agg_decode_correct_tok_s') is not None: print(s.get('tag'), s.get('agg_decode_correct_tok_s'), s.get('total_tokens'), s.get('finishes'))
    except Exception as e: print('bad', str(e)[:60])
EOF
echo "##### C9 analyzer"; python3 $D/c5-analyze.py C9 2>&1 | cut -c1-200 | tail -n 14
