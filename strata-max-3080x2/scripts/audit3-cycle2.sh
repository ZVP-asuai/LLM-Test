#!/bin/bash
# audit3-cycle2.sh — upstream, SMT-топология + aux_cpus, API draft, прошлый автономный цикл. Только чтение.
S=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/source
R=/var/lib/strata-data/strata-restored-20261208
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
A=/var/lib/strata-data/ct128-autonomous-lab
echo =TIME=; date "+%T"
echo =UPSTREAM_URL=; grep -rhoE "github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+" $S/README.md $S/docs 2>/dev/null | sort | uniq -c | sort -rn | head -4
echo =SMT=
for n in 0 4 18 19 20 22 36 42 43 44 46 47 48 49 50 52 53 56 58 59 60 61 62 63; do printf "%s:core=%s:sib=%s  " $n "$(cat /sys/devices/system/cpu/cpu$n/topology/core_id 2>/dev/null)" "$(cat /sys/devices/system/cpu/cpu$n/topology/thread_siblings_list 2>/dev/null)"; done; echo
echo =AUX_HPP=; sed -n '1,70p' $S/engine/include/strata/platform/aux_cpus.hpp | cut -c1-230
echo =API_DRAFT_SERVER=; grep -n "draft" $C/serve/server.py | cut -c1-200 | head -30
echo =API_DRAFT_GEN=; grep -n 'draft=\|"draft"\|draft_rule\|draft-rule' $S/engine/src/program/generate.cpp | cut -c1-220 | head -24
echo =SPLIT_MTP=; grep -n -B2 -A6 "STRATA_SPLIT_MTP_BATCH" $S/engine/src/program/generate.cpp | cut -c1-230 | head -40
echo =PREFILL_CHUNK_LOG=; tail -n +4018 $R/server.log | grep -iE "chunk|prompt tokens|prefill:|tokens/s|prompt ms|prompt=" | cut -c1-240 | head -24
echo =PREV_NEXT=; cat $A/NEXT.md 2>&1 | head -30
echo =PREV_REJECTED=; cat $A/REJECTED.md 2>&1 | head -60
echo =PREV_TECH=; cat $A/TECH-STATUS.json 2>&1 | head -60
echo =END=; date "+%T"
