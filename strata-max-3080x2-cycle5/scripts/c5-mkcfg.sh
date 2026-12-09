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
    for i in range(len(lst)-len(old)+1):
        if lst[i:i+len(old)] == old:
            lst[i:i+len(old)] = new; return
    raise SystemExit('seq not found: %r' % (old,))
pin = load('PIN')
print('PIN args tail:', pin['args'][-16:])
# PIN + --aux-cpus auto
c = copy.deepcopy(pin); a = c['args']; rep(a, ['--aux-cpus','23'], ['--aux-cpus','auto']); save('PINAUX', c)
# PIN + --prefill auto:16384
c = copy.deepcopy(pin); a = c['args']; rep(a, ['--prefill','auto'], ['--prefill','auto:16384']); save('PINPREF', c)
# PIN + MTP spec 4 + STRATA_SPLIT_MTP_BATCH=1 (то же превращение BASE -> MTP2B, применённое к PIN)
c = copy.deepcopy(pin); a = c['args']
rep(a, ['dflash2','--draft-model',PACK,'--draft-fallback','none'], ['mtp'])
rep(a, ['--spec','8','--draft-cap','16','--draft-conf','0.85'], ['--spec','4'])
c['env']['STRATA_SPLIT_MTP_BATCH'] = '1'; c['drafting'] = 'mtp'
rep(c['user_args'], ['--spec','8','--draft-cap','16'], ['--spec','4'])
rep(c['user_args'], ['--draft-model',PACK], [])
rep(c['user_args'], ['--draft-conf','0.85'], [])
save('PINMTP2B', c)
print('saved PINAUX PINPREF PINMTP2B')
EOF
for T in PINAUX PINPREF PINMTP2B; do echo "=== PIN vs $T"; diff $D2/c2-PIN.json $D2/c2-$T.json; done
echo "=== MTP2B vs PINMTP2B"; diff $D2/c2-MTP2B.json $D2/c2-PINMTP2B.json
echo "=== placement in PINMTP2B"; python3 -c "
import json
c=json.load(open('$D2/c2-PINMTP2B.json')); a=c['args']
for k in ('--pool-workers','--pool-cores','--host-core','--aux-cpus','--prefill','--spec'):
    print(k, a[a.index(k)+1] if k in a else None)
print('user_args', c['user_args']); print('env', c['env']); print('drafting', c['drafting'])"
sed 's/c4-/c5-/g' $D/c4-analyze.py > $D/c5-analyze.py; grep -c "c5-" $D/c5-analyze.py; grep -n "c4-" $D/c5-analyze.py | head
echo "=== C9 progress"; cat $D/chain-C9.console | cut -c1-250; ls -la $D/c5-q-C9-BASE/ 2>/dev/null | tail -5; cut -c1-400 $D/c5-q-C9-BASE.console 2>/dev/null
