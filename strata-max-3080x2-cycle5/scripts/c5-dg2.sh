D=/root/strata-research-20261208
echo "NOW $(date +%T)"
python3 - <<'EOF'
import json
for l in open('/root/strata-research-20261208/c5-probes-ARM.jsonl'):
    try:
        r=json.loads(l); s=r.get('summary',r)
        print(s.get('tag'), s.get('agg_decode_correct_tok_s'), s.get('total_tokens'), s.get('finishes'), str(s.get('errors'))[:300])
    except Exception as e: print('bad line', str(e)[:80])
EOF
echo "-- server-c5-ARM.log tail"; tail -n 25 $D/server-c5-ARM.log | cut -c1-330
echo "-- direct probe"; NONCE=0 timeout 60 python3 $D/parC2.py 1 DIAG-$(date +%H%M%S) /root/q-strata/q_code_python.txt 384 $D/c5-probes-DIAG.jsonl http://127.0.0.1:8083 2>&1 | tail -n 6 | cut -c1-600
echo "-- raw curl (non-stream)"; curl -s -m 60 http://127.0.0.1:8083/v1/chat/completions -H 'Content-Type: application/json' -d '{"model":"qwen3.8","messages":[{"role":"user","content":" Say hi."}],"max_tokens":16,"temperature":0}' | cut -c1-500
