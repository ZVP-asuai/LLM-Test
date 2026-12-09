D2=/var/lib/strata-data/strata-research-20261208
for T in AUX PREF MTP2B DCONF MTP2; do echo "=== BASE vs $T"; diff $D2/c2-BASE.json $D2/c2-$T.json; done
echo "=== cat BASE user_args"; python3 - <<'EOF'
import json
c=json.load(open('/var/lib/strata-data/strata-research-20261208/c2-BASE.json'))
print(json.dumps(c['user_args']))
for k in ('exe','cwd','drafting','parallel','model_name','gpu','vision','log','host','port','lib_dirs','args'):
    print(k, '=', json.dumps(c.get(k))[:300])
EOF
echo "=== markers"; ls $D2/*.no128 $D2/*.long255 $D2/*.long128 2>/dev/null
echo "=== R dir"; ls -la /var/lib/strata-data/strata-restored-20261208/ | awk '{print $5, $6, $7, $8, $9}'
echo "=== prod unit"; systemctl cat strata-restored 2>/dev/null | grep -E "ExecStart|WorkingDirectory|RuntimeMax" | cut -c1-600
ls /etc/systemd/system/ | grep -i strata; ls /etc/systemd/system/*.service 2>/dev/null | grep -i -E "strata|llm" ; systemctl list-units --all 2>/dev/null | grep -i strata
