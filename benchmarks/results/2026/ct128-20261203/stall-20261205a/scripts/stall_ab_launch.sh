#!/bin/bash
# stall_ab_launch.sh — GPU LAB: отцепленный запуск опыта «остановка перед первым токеном» (stall_ab.sh) через stage3_launch.sh.
# Две записи на A, движок S3 (s3-ctrl), 4 повтора, окна 32k+64k: с читателем /proc движка (R+) и без него (контроль опыта).
S=/var/lib/strata-data/ct128-lab-20261204/stage2
export SCRIPT=stall_ab.sh
bash "$S/stage3_launch.sh" stall-20261205a "" "R+3090:s3-ctrl:4:32k,64k" "3090:s3-ctrl:4:32k,64k"
