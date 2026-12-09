D=/root/strata-research-20261208
echo "NOW $(date +%T)"
grep -aE "^=== |^--- |^API_|^STAGEQ5|^DEADLINE|^THERMAL|MISSING" $D/chain-C9.console | cut -c1-200
echo "== BASE quality console"; cut -c1-420 $D/c5-q-C9-BASE.console 2>/dev/null | tail -n 12
echo "== PIN quality console"; cut -c1-420 $D/c5-q-C9-PIN.console 2>/dev/null | tail -n 12
tail -n 2 $D/c5-temp-C9.log
nvidia-smi --query-gpu=index,temperature.gpu,power.draw --format=csv,noheader
