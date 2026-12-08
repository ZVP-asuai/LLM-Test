S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source/engine
echo "== diag_pool_on uses"; grep -rn "diag_pool_on" $S/src | cut -c1-220 | head -12
echo "== generate.cpp 14900-15040"; sed -n '14900,15040p' $S/src/program/generate.cpp | cut -c1-250
