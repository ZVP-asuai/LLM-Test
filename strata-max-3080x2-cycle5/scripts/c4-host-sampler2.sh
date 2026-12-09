#!/bin/bash
# c4-host-sampler2.sh (аргумент 1 = число итераций) — аудит Proxmox HOST в режиме чтения (цикл 4), ничего не меняет.
# Каждые ~3 с: загрузка всех логических CPU >=10 % (звёздочка = вне набора CPU лаборатории), сумма CPU контейнера CT131
# по его cgroup cpu.stat, верхние потоки хоста (top -H), MemAvailable. Останавливается self-terminating (N итераций).
CPUS="0 4 18 19 20 22 36 42 43 44 46 47 48 49 50 52 53 56 58 59 60 61 62 63"
CG=""
for p in /proc/[0-9]*; do
  x=$(awk -F: '/^0::/{print $3}' $p/cgroup 2>/dev/null | grep -m1 '/lxc/131')
  [ -n "$x" ] && { CG=/sys/fs/cgroup$(echo "$x" | cut -d/ -f1-3); break; }
done
echo "HOST_SAMPLER_START $(date +%T) CG131=$CG lab_cpus=$CPUS nproc=$(nproc)"
cpu1() { awk '/^cpu[0-9]+/{print $1,$2,$3,$4,$5,$6,$7,$8,$9}' /proc/stat; }
cg1() { if [ -n "$CG" ] && [ -r "$CG/cpu.stat" ]; then awk '/^usage_usec/{print $2}' "$CG/cpu.stat"; else echo 0; fi; }
for i in $(seq 1 ${1:-${N_ITER:-640}}); do
  a=$(cpu1); c1=$(cg1); sleep 1; b=$(cpu1); c2=$(cg1)
  echo "T $(date +%T) ct131_cpu=$(( (c2-c1) / 10000 ))% hostcpu:$(awk -v cpus=" $CPUS " 'NR==FNR{for(i=2;i<=NF;i++) a[$1,i]=$i; next} {t=0; for(i=2;i<=NF;i++) t+=$i-a[$1,i]; if(t>0){ bs=100*(t-($5-a[$1,5])-($6-a[$1,6]))/t; if(bs>=10){ n=substr($1,4); tag=(index(cpus," " n " "))?"":"*"; printf " %s%s:%d", n, tag, bs }}}' <(echo "$a") <(echo "$b"))"
  top -H -b -n 2 -d 1 -w 220 | awk '/^top -/{n++} n==2 && /^[ ]*[0-9]+/' | head -n 10 | awk '{printf "%s(%s)=%s%% ", $12, $1, $9}'; echo
  grep MemAvailable /proc/meminfo | tr -s ' \n' ' '; echo
done
echo "HOST_SAMPLER_END $(date +%T)"
