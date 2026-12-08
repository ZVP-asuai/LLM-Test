S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source/engine
echo "== pool.cpp 740-850"; sed -n '740,850p' $S/src/kernels/cpu/pool.cpp | cut -c1-230
echo "== pcie share source"; grep -rn -E "GB/s of expert bytes|us per missed expert" $S/src | cut -c1-240 | head -8
