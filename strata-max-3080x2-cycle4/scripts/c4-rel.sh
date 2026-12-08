date +%T
curl -s -m 20 "https://api.github.com/repos/Niko1221/Strata/releases/tags/v0.2.29" | python3 -c "
import json,sys
d=json.load(sys.stdin)
for a in d.get('assets',[]): print(a['name'], a['size'], a.get('digest'))
" 2>&1 | head -30
echo "== chain"; grep -E "^---|^===|API_|DEADLINE|PCIe share|diag-pool" /root/strata-research-20261208/chain-C5.console | cut -c1-330 | tail -n 12
