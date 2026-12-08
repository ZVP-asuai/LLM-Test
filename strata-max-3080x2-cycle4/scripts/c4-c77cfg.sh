D2=/var/lib/strata-data/strata-research-20261208
python3 - <<'PY'
import json
D2='/var/lib/strata-data/strata-research-20261208'
x=json.load(open(D2+'/c2-BASE.json'))
x['cwd']='/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.77-linux-x86_64'
json.dump(x,open(D2+'/c2-C77.json','w'),indent=1)
print(x['cwd'], x['env'].get('STRATA_DIAG_POOL'))
PY
chmod 644 $D2/c2-C77.json
echo "== chain"; grep -E "^---|^===|API_|DEADLINE|PCIe share|diag-pool|CPU workers|pool workers|resident|free with" /root/strata-research-20261208/chain-C5.console | cut -c1-440 | tail -n 14
date +%T
