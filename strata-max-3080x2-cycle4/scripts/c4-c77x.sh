U=/var/lib/strata-data/strata-research-20261208/upstream; E=/var/lib/strata-data/ct128-lab-20261130/engines
C77=$E/strata-control-0.1.77-linux-x86_64
mkdir -p $C77 && tar xzf $U/strata-control-0.1.77-linux-x86_64.tar.gz -C $C77; echo "tar_rc=$?"
ls $C77 | tr '\n' ' '; echo; cat $C77/BUNDLE.json 2>/dev/null | head -c 600; echo; cat $C77/COMMIT | head -n 2
ls $C77/python/bin/ | tr '\n' ' '; echo
echo "== chain"; grep -E "^---|^===|DEADLINE|PCIe share|diag-pool" /root/strata-research-20261208/chain-C5.console | cut -c1-420 | tail -n 10
date +%T
