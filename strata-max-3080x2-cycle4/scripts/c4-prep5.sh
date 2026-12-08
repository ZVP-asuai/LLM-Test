S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source/engine
P=$S/src/kernels/cpu/pool.cpp
echo "== diag_pool_print"; grep -n "diag_pool_print\|dg_[a-z_]*_ *=\|dg_calls_" $P | cut -c1-200 | head -40
echo "== 1005-1040"; sed -n '1005,1040p' $P | cut -c1-240
echo "== 1575-1625"; sed -n '1575,1625p' $P | cut -c1-240
