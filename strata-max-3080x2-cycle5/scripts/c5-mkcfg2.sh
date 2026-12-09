D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
python3 - <<'EOF'
import json, copy
D2='/var/lib/strata-data/strata-research-20261208'
PACK='/var/lib/strata-data/ct128-tuned-lab/qwen3.8-flash-next-dflash2.strata1.q4_0-selq4.pack'
def load(t): return json.load(open(f'{D2}/c2-{t}.json'))
def save(t,c):
    with open(f'{D2}/c2-{t}.json','w') as f:
        json.dump(c, f, indent=1, ensure_ascii=False); f.write('\n')
def rep(lst, old, new):
    s=[str(x) for x in lst]; o=[str(x) for x in old]
    for i in range(len(s)-len(o)+1):
        if s[i:i+len(o)] == o:
            lst[i:i+len(o)] = new; return
    raise SystemExit('seq not found: %r' % (old,))
pin = load('PIN')
c = copy.deepcopy(pin); a = c['args']
rep(a, ['dflash2','--draft-model',PACK,'--draft-fallback','none'], ['mtp'])
rep(a, ['--spec','8','--draft-cap','16','--draft-conf','0.85'], ['--spec','4'])
c['env']['STRATA_SPLIT_MTP_BATCH'] = '1'; c['drafting'] = 'mtp'
rep(c['user_args'], ['--spec','8','--draft-cap','16'], ['--spec','4'])
rep(c['user_args'], ['--draft-model',PACK], [])
rep(c['user_args'], ['--draft-conf','0.85'], [])
save('PINMTP2B', c)
print('saved PINMTP2B')
EOF
echo "=== PIN vs PINMTP2B"; diff $D2/c2-PIN.json $D2/c2-PINMTP2B.json
echo "=== MTP2B vs PINMTP2B"; diff $D2/c2-MTP2B.json $D2/c2-PINMTP2B.json
sha256sum $D2/c2-PINAUX.json $D2/c2-PINPREF.json $D2/c2-PINMTP2B.json | cut -c1-90
echo "=== C9 progress"; tail -n 4 $D/c5-q-C9-BASE.console 2>/dev/null | cut -c1-330; echo "now $(date +%T)"
