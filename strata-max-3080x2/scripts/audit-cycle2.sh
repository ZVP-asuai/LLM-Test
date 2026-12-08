#!/bin/bash
# audit-cycle2.sh — стартовый аудит исследовательского цикла 2 (CT128). Только чтение.
R=/var/lib/strata-data/strata-restored-20261208
L=/var/lib/strata-data/ct128-lab-20261130
S=$L/qwen-256k/rebase-0223/port-legacy
echo =TIME=; date "+%F %T"
echo =API=; curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/v1/models
echo =UNIT=; systemctl is-active strata-restored 2>&1
echo =CFG=; cat $R/config-run.json
echo =DATA_ROOT=; ls -la /var/lib/strata-data/ | head -40
echo =LAB_ROOT=; ls -la $L | head -30
echo =ENGINES=; ls -la $L/engines/ 2>/dev/null | head -30
echo =ENGINE_DIRS=; for d in $L/engines/*/; do echo "-- $d"; ls "$d" 2>/dev/null | head -12; done
echo =SRC_LAYOUT=; ls -la $S 2>/dev/null | head -20
echo =SRC_GIT=; git -C $S/source remote -v 2>&1 | head -3; git -C $S/source log --oneline -3 2>&1 | head -5
echo =SRC_TREE=; ls $S/source 2>/dev/null | head -30
echo =GPU=; nvidia-smi --query-gpu=index,name,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max,memory.used,memory.total,temperature.gpu,power.draw,power.limit,clocks.sm,clocks.mem --format=csv
echo =TOPO=; nvidia-smi topo -m 2>&1 | head -10
echo =CPU=; nproc; taskset -pc 1 2>&1; lscpu 2>/dev/null | grep -E "Model name|NUMA node\(|Socket|Thread|Core|MHz|L2|L3"
echo =MEM=; free -g | head -3
echo =NET_GH=; timeout 8 curl -s -o /dev/null -w "%{http_code}\n" https://api.github.com 2>&1 || echo NO_NET
echo =END=; date "+%T"
