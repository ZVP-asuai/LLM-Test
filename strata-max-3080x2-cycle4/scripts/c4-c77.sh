U=/var/lib/strata-data/strata-research-20261208/upstream; E=/var/lib/strata-data/ct128-lab-20261130/engines
F=strata-control-0.1.77-linux-x86_64.tar.gz
cd $U && curl -sL -m 150 -o $F https://github.com/Niko1221/Strata/releases/download/v0.2.29/$F; echo "curl_rc=$?"
ls -la $F; sha256sum $F
echo "== tar top"; tar tzf $F | head -n 4
echo "expected 211d41214fe31399e2e84acf320ce56c974bf5eb5c000853a5e55165f6c9bc82"
echo "== control 0.1.70 layout"; ls $E/strata-control-0.1.70-linux-x86_64 | head -n 12
date +%T
