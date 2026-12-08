S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy
date +%T; ls $S | head -30
echo "== files"; grep -rIl -E "DIAG_POOL|pcie_frac|PCIe share" $S --include=*.cpp --include=*.cu --include=*.h --include=*.cuh --include=*.hpp --include=*.cc 2>/dev/null | head -20
echo "== DIAG_POOL"; grep -rn -E "DIAG_POOL" $S --include=*.cpp --include=*.cu --include=*.h --include=*.cuh --include=*.hpp --include=*.cc 2>/dev/null | cut -c1-260 | head -20
echo "== strings"; strings -n 8 $S/build/strata | grep -n -E "DIAG_POOL|pool: |pool diag|diag pool|strata pool" | cut -c1-240 | head -40
