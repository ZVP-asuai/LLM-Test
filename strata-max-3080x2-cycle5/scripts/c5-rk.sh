D=/root/strata-research-20261208
python3 $D/c5-recheck.py 2>&1 | tee $D/c5-recheck.txt
echo "##### chain"; grep -aE "^=== |^--- |^STAGEQ5|^RESTART|^RECREAT|^API_8080|^TABLES|^[A-Z0-9-]+ +[0-9]" $D/chain-C9.console | cut -c1-200 | tail -n 40
echo "##### 255k reasoning: facts"; for T in BASE PIN; do echo "== $T"; python3 - $D/c5-q-C9-$T/answers/needle_255k.txt <<'EOF'
import sys,re
t=open(sys.argv[1],encoding='utf-8').read()
codes=['GH-8317-VB','WD-4026-KL','SX-1568-JM']
print('codes_in_reasoning', [c for c in codes if c in t], 'sum13911_in_reasoning', '13911' in t, 'len', len(t))
print(t[-900:])
EOF
done
echo "NOW $(date +%T)"
