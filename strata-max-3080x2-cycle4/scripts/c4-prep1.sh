date +%T
python3 - <<'PY'
import json
c=json.load(open('/var/lib/strata-data/strata-restored-20261208/config-run.json'))
for k,v in c.items():
    print(k,'=', v if k!='args' else ' '.join(map(str,v)))
PY
echo "== engines"; ls /var/lib/strata-data/ct128-lab-20261130/engines/
echo "== research dir"; ls /root/strata-research-20261208 | tr '\n' ' '
echo; echo "== configs"; ls /var/lib/strata-data/strata-research-20261208/
