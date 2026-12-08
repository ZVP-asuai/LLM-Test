G=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source/engine/src/program/generate.cpp
echo "== help"; sed -n '1449,1460p' $G | cut -c1-200
echo "== aux help"; grep -n -B1 -A6 '"  --aux-cpus' $G | cut -c1-200 | head -14
echo "== placement code"; sed -n '4655,4716p' $G | cut -c1-210
