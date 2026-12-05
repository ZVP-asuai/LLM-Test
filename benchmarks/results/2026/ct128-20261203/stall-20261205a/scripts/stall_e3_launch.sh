#!/bin/bash
# stall_e3_launch.sh — GPU LAB: отцепленный запуск проверки обхода остановки перед первым токеном (stall_ab.sh) через
# stage3_launch.sh. Одна запись на A, движок S3 с настройкой аллокатора glibc (вариант s3-glibc-nt), читатель /proc движка
# включён (R+), 4 повтора, окна 32k+64k. Сравнение с записью 3090-s3-ctrl-rd опыта stall-20261205a (читатель включён).
S=/var/lib/strata-data/ct128-lab-20261204/stage2
export SCRIPT=stall_ab.sh
bash "$S/stage3_launch.sh" stall-20261205c "" "R+3090:s3-glibc-nt:4:32k,64k"
