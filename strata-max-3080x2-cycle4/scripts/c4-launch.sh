D=/root/strata-research-20261208
wc -l $D/chain-cycle4.sh; bash -n $D/chain-cycle4.sh && echo SYNTAX_OK || exit 1
chmod 755 $D/chain-cycle4.sh
cd $D
nohup setsid bash -c 'for i in $(seq 1 32); do timeout 100 python3 c3-sampler3.py c4-sampler-$i.txt 95 2>>c4-sampler.err; done; echo SAMPLER_END $(date +%T) >> c4-sampler.err' > /dev/null 2>&1 < /dev/null &
nohup setsid nvidia-smi dmon -s pumt -o T -d 2 -c 1250 > $D/c4-dmon.txt 2>&1 < /dev/null &
nohup setsid timeout 2400 nvidia-smi --query-gpu=index,pcie.link.gen.current,clocks.sm,power.draw,utilization.gpu,temperature.gpu --format=csv,noheader -l 5 > $D/c4-link.txt 2>&1 < /dev/null &
sleep 2
ls /root/qe-lab/prompts/ | tr '\n' ' '; echo
date +%T
DEADLINE_TIME=00:55:00 nohup setsid bash $D/chain-cycle4.sh C5 BASE MTP2 BASE2 AUX PREF BASE3 BASE4 MTP2B > $D/chain-C5.console 2>&1 < /dev/null &
sleep 3; date +%T; echo LAUNCHED; head -n 12 $D/chain-C5.console
