#!/usr/bin/env bash
# watch-after.sh — ждёт QUALITY2_RERUN_DONE, затем: ngram-spot -> tf2-retry.
set -u
LAB=/opt/ct128-lab; LOG=$LAB/logs
i=0
until grep -qa QUALITY2_RERUN_DONE $LOG/rerun-quality.log 2>/dev/null || [ $i -ge 40 ]; do sleep 15; i=$((i+1)); done
grep -qa QUALITY2_RERUN_DONE $LOG/rerun-quality.log 2>/dev/null || { echo RERUN_NOT_DONE; exit 1; }
sleep 5
bash $LAB/lab/run-ngram-spot.sh > $LOG/ngram-spot.log 2>&1
bash $LAB/lab/run-tf2.sh > $LOG/tf2-retry.log 2>&1
echo AFTER_CHAIN_DONE
