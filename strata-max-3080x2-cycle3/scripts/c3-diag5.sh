# c3-diag5.sh — прод :8080 (ленивая загрузка): серия проб + телеметрия GPU каждые 1 с (dmon: мощность, такты, PCIe MB/s; link: gen/width/throttle)
D=/root/strata-research-20261208; cd $D; OUT=$D/c3-diag5; rm -f $OUT-*
LOG=/var/lib/strata-data/strata-restored-20261208/server.log; N0=$(wc -l < $LOG)
SHORT=/root/q-strata/q_code_python.txt; FILL=/root/qe-lab/prompts/fill_8k.txt
nvidia-smi dmon -i 0,1 -s pumt -o T -d 1 > $OUT-dmon.txt 2>&1 & DM=$!
( while :; do echo "$(date +%T) $(nvidia-smi --query-gpu=index,pcie.link.gen.current,pcie.link.width.current,clocks_throttle_reasons.active,clocks.sm,clocks.mem,power.draw,utilization.gpu --format=csv,noheader,nounits | tr '\n' ';')"; sleep 1; done ) > $OUT-link.txt 2>&1 & LK=$!
( while :; do t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1); echo "$(date +%T) $t" >> $OUT-temp.log; [ "$t" -ge 70 ] && { echo "THERMAL_STOP $t" >> $OUT-temp.log; touch $OUT-STOP; pkill -f "parN.py"; break; }; sleep 2; done ) & WD=$!
nohup python3 $D/c3-sampler3.py $OUT-sampler.txt 250 > $OUT-sampler.err 2>&1 &
echo "DIAG5_START $(date +%T)"; curl -s -o /dev/null -w "api8080=%{http_code}\n" http://127.0.0.1:8080/v1/models
cd /root/strata-phase2-20261208
for i in 1 2 3 4 5 6 7 8 9 10; do [ -f $OUT-STOP ] && break; python3 parN.py 1 "D5-s$i" $SHORT 384 $OUT-probes.jsonl http://127.0.0.1:8080 > /dev/null 2>&1; echo "$(date +%T) D5-s$i"; done
for i in 1 2 3 4; do [ -f $OUT-STOP ] && break; python3 parN.py 1 "D5-8k$i" $FILL 384 $OUT-probes.jsonl http://127.0.0.1:8080 > /dev/null 2>&1; echo "$(date +%T) D5-8k$i"; done
kill $DM $LK $WD 2>/dev/null; pkill -f "c3-sampler3.py"; echo "DIAG5_DONE $(date +%T) temp_max=$(awk '{if($2>m)m=$2} END{print m}' $OUT-temp.log)"
echo "=PROBES"; python3 $D/table-c2.py $OUT-probes.jsonl "D5-" | awk '{printf "%s %s tok/s %s tok ttft %s | ", $1, $2, $3, $4, $6} END{print ""}'
echo "=ENGINE"; tail -n +$N0 $LOG | grep -E "the CPU pool takes|generated in" | cut -c1-230
echo "=DMON per second: g0 pwr/sm/rxpci/txpci | g1 pwr/sm/rxpci/txpci"
awk '/^#/ { for(i=1;i<=NF;i++){h[i]=$i; sub(/^#/,"",h[i])} P=0; for(i=1;i<=NF;i++){ if(h[i]=="pwr")P=i; if(h[i]=="sm")S=i; if(h[i]=="rxpci")R=i; if(h[i]=="txpci")T=i } next }
NF>8 { s="pwr=" $P " sm=" $S " rx=" $R " tx=" $T; if ($2==0) a=$1 " g0[" s "]"; else if ($2==1 && a!="") { print a " g1[" s "]"; a="" } }' $OUT-dmon.txt | awk 'NR%2==1' | cut -c1-120 | tr '\n' '|' | fold -w 2300
echo; echo "=LINK (every 6th; always if gen!=4 or throttle!=0)"; grep -v "^#" $OUT-dmon.txt | head -n 2
awk 'NR%6==1 || ($3!=4 && $2==0) || ($10!=4 && $2==1) {print}' $OUT-link.txt | cut -c1-200 | tr '\n' '|' | fold -w 2300; echo
echo "=SAMPLER (pool rt>300: time pool_rt pool_dl host_rt host_dl)"; awk -F'[ =]+' '/pool n=/{for(i=1;i<=NF;i++){if($i=="pool"){pr=$(i+3);pd=$(i+4)} if($i=="host"){hr=$(i+3);hd=$(i+4)}} if (pr+0>300) print substr($1,3,8), pr, pd, hr, hd}' $OUT-sampler.txt | awk 'NR%3==1' | tr '\n' ';' | cut -c1-1500; echo; head -n 2 $OUT-sampler.err
