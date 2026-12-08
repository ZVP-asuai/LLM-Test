# c3-c4.sh — «база — вариант» на свежих экземплярах (цепочка cycle2c, MINI): BASE и PF15 (BASE + --pcie-frac 0.15),
# с телеметрией GPU (dmon, link) и выборкой потоков в контейнере
D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208; cd $D
B=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata
echo "=help pcie-frac"; (cd $(dirname $B) && HOME=/tmp timeout 20 ./strata --help 2>&1 | grep -A5 -E -- "--pcie-frac" | cut -c1-330 | head -n 14)
python3 - <<'PY'
import json
D2='/var/lib/strata-data/strata-research-20261208'
x=json.load(open(D2+'/c2-BASE.json'))
if '--pcie-frac' not in x['args']: x['args']+=['--pcie-frac','0.15']
json.dump(x,open(D2+'/c2-PF15.json','w'),indent=1)
print('PF15 args tail:', x['args'][-6:])
PY
chmod 644 $D2/c2-PF15.json
OUT=$D/c3-diag6; rm -f $OUT-*
nvidia-smi dmon -i 0,1 -s pumt -o T -d 1 > $OUT-dmon.txt 2>&1 & DM=$!
( while :; do echo "$(date +%T) $(nvidia-smi --query-gpu=index,pcie.link.gen.current,clocks_throttle_reasons.active,clocks.sm,power.draw,utilization.gpu --format=csv,noheader,nounits | tr '\n' ';')"; sleep 1; done ) > $OUT-link.txt 2>&1 & LK=$!
nohup python3 $D/c3-sampler3.py $OUT-sampler.txt 330 > $OUT-sampler.err 2>&1 &
echo "C4_START $(date +%T)"
DEADLINE_TIME=23:50:00 MINI=1 nohup setsid bash chain-cycle2c.sh C4 BASE PF15 > chain-C4.console 2>&1 < /dev/null &
for i in $(seq 1 66); do grep -q "=== CHAIN_DONE C4" chain-C4.console 2>/dev/null && break; sleep 5; done
kill $DM $LK; pkill -f c3-sampler3.py
echo "C4_END $(date +%T)"; grep -E "CHAIN_START|CHAIN_DONE|API_|_DONE|THERMAL|DEADLINE|engine/rc|RESTART|RECREATING|^active|^inactive|^running" chain-C4.console
echo "=PROBES"; python3 $D/table-c2.py $D/c2-probes-C4.jsonl "C4-"
echo "=PCIe share"; grep "the CPU pool takes" $D/server-c2-C4.log | sed -E 's/.*takes //; s/ per missed expert \(/ us (/; s/ of expert bytes\), the link /) link /; s/ GB\/s -> pcie_frac / frac /' | cut -c1-90
echo "=generated"; grep -E "generated in" $D/server-c2-C4.log | sed -E 's/strata serve: prompt //' | cut -c1-165
echo "=DMON header"; grep -m1 "^#" $OUT-dmon.txt
echo "=DMON active rows (pwr>60): time gpu pwr | rest from sm"; awk '$3>60 {printf "%s %s %s |", $1,$2,$3; for(i=6;i<=NF;i++) printf " %s", $i; printf "; "} $3>60 && seen[$2]++>=6 {seen[$2]=0}' $OUT-dmon.txt | fold -w 2100; echo
echo "=LINK active (sm>300 or gen!=4), every 5th"; awk -F'[,; ]+' '$6>300 || $3!=4 || $14>300 || $11!=4' $OUT-link.txt | awk 'NR%5==1' | cut -c1-140 | tr '\n' '|' | fold -w 2100; echo
echo "=SAMPLER active"; awk -F'[ =]+' '/pool n=/{for(i=1;i<=NF;i++){if($i=="pool"){pr=$(i+3);pd=$(i+4)} if($i=="host"){hr=$(i+3);hd=$(i+4)}} if (pr+0>300) print substr($1,3,8), "pool_rt="pr, "dl="pd, "host_rt="hr, "dl="hd}' $OUT-sampler.txt | awk 'NR%5==1' | tr '\n' ';' | fold -w 2100; echo; head -n 2 $OUT-sampler.err
