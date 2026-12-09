D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
echo "NOW $(date +%T)"
bash -n $D/chain-cycle5.sh && echo BASH_SYNTAX_OK
python3 -m py_compile $D/stageQ5.py && echo PY_SYNTAX_OK
ls -la $D/stageQ5.py $D/chain-cycle5.sh $D/parC2.py $D/table-c2.py $D/c4-analyze.py 2>&1 | awk '{print $5, $9}'
echo "-- configs"; ls -la $D2/c2-BASE.json $D2/c2-PIN.json $D2/c2-PIN2.json $D2/c2-AUX.json $D2/c2-PREF.json $D2/c2-MTP2B.json 2>&1 | awk '{print $5, $9}'
echo "-- BASE vs PIN"; diff $D2/c2-BASE.json $D2/c2-PIN.json
echo "-- BASE sha"; sha256sum $D2/c2-BASE.json $D2/c2-PIN.json /var/lib/strata-data/strata-restored-20261208/config-run.json | cut -c1-80
echo "-- BASE env/args"; python3 - <<'EOF'
import json
c=json.load(open('/var/lib/strata-data/strata-research-20261208/c2-BASE.json'))
print(list(c.keys()))
print('env', c.get('env'))
a=c.get('user_args',[]); print('args', ' '.join(a))
EOF
echo "-- model name in parC2"; grep -n "model" $D/parC2.py | head -5
echo "-- prompts"; wc -c /root/qe-lab/prompts/fill_64k.txt /root/qe-lab/prompts/fill_192k.txt /root/qe-lab/prompts/fill_255k.txt /root/q-strata/q_*.txt | tail -12
echo "-- state"; systemctl is-active strata-restored strata-c2 2>&1; curl -s -o /dev/null -w "api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader
ps -eo pid,etime,comm,args | grep -E "sampl|watch|chain-|dmon" | grep -v grep | cut -c1-160
ls $D/ | grep -c "^c4-" 
