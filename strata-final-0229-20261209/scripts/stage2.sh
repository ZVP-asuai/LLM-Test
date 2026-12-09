#!/bin/bash
# stage2.sh — финальная серия MTP против DFlash2 (+ контрольный экземпляр прежнего проверенного конфига) на лабораторном
# экземпляре :8084; прод :8080 на время серии останавливается. Ключ 1 — порядок вариантов, ключ 2 — метка.
F=/var/lib/strata-data/final-20261209
PLAN=${1:-DF2,MTP,MTP,DF2,DF2,MTP,PREV}
TAG=${2:-main}
nohup python3 $F/bin/final-run.py --plan "$PLAN" --tag "$TAG" --allow-stop-prod > $F/tests/series-$TAG.log 2>&1 &
echo "stage2 started pid $! plan=$PLAN $(date +%T)"
