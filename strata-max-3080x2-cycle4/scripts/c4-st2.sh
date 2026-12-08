date +%T
G=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source/engine/src/program/generate.cpp
sed -n '1459,1461p' $G | cut -c1-260
D=/root/strata-research-20261208
echo "== C5 console tail"; grep -aE "^=== |^--- |DEADLINE|API_" $D/chain-C5.console | tail -n 12
echo "== MTP2B engine lines"; grep -aE "PCIe share" $D/c4-log-C5-MTP2B.txt 2>/dev/null | tail -n 2 | cut -c1-200
grep -a "the CPU pool takes" /var/lib/strata-data/strata-restored-20261208/server.log | tail -n 3 | cut -c1-200
echo "== probes C5 (last)"; tail -n 3 $D/c4-probes-C5.jsonl | cut -c1-260
echo "== procs"; pgrep -fa "chain-cycle|c4-watch|c3-sampler|dmon|parC2" | cut -c1-110
systemctl is-active strata-c2 strata-restored
nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader
