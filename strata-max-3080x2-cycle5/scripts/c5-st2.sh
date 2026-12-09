D=/root/strata-research-20261208
echo "NOW $(date +%T)"; systemctl is-active strata-c2 strata-restored 2>&1 | tr '\n' ' '; echo
curl -s -o /dev/null -w "api8083=%{http_code} " http://127.0.0.1:8083/v1/models; curl -s -o /dev/null -w "api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models
echo "-- ARM probes:"; python3 - <<'EOF'
import json
try:
    for l in open('/root/strata-research-20261208/c5-probes-ARM.jsonl'):
        try:
            s=json.loads(l).get('summary',{})
            print(s.get('tag'), s.get('agg_decode_correct_tok_s'), s.get('total_tokens'), s.get('finishes'), s.get('errors'))
        except Exception as e: print('bad line', str(e)[:80])
except FileNotFoundError: print('no file')
EOF
echo "-- server-c5-ARM.log tail:"; tail -n 4 $D/server-c5-ARM.log | cut -c1-260
echo "-- temp:"; tail -n 1 $D/c5-temp-ARM.log; grep -c THERMAL_STOP $D/c5-temp-ARM.log
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.draw --format=csv,noheader
ls $D/c5-log-ARM-* 2>/dev/null
