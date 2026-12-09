# c5-prodswitch.sh — CT128 (stdin): перевод прода на PIN (configs/c2-PIN.json побайтно -> $R/config-run-pin.json),
# резервная копия исходного конфига, пересоздание экземпляра прода, проверка скорости на самом проде (8080).
R=/var/lib/strata-data/strata-restored-20261208; D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208
P=/root/qe-lab/prompts; Q=/root/q-strata; LOGF=$R/server.log; OUT=$D/c5-prod-switch.txt
{
echo "=== PROD_SWITCH $(date +%T)"
[ -f $R/config-run.json.pre-cycle5-20261209 ] || cp -p $R/config-run.json $R/config-run.json.pre-cycle5-20261209
cp -f $D2/c2-PIN.json $R/config-run-pin.json; chmod 644 $R/config-run-pin.json
sha256sum $R/config-run.json $R/config-run.json.pre-cycle5-20261209 $R/config-run-pin.json $D2/c2-PIN.json | cut -c1-110
bash $D/c5-arm-restore.sh config-run-pin.json
n0=$(wc -l < $LOGF)
( while :; do t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1)
    echo "$(date +%T) PROD $t" >> $D/c5-temp-PROD.log
    if [ "$t" -ge 70 ]; then echo "THERMAL_STOP PROD $t" >> $D/c5-temp-PROD.log; systemctl stop strata-restored; break; fi; sleep 2; done ) & echo $! > $D/.wd5-PROD
mp() { t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1)
  [ "$t" -ge 70 ] && { echo "THERMAL_STOP $1 $t"; return 1; }
  NONCE=0 python3 $D/parC2.py 1 "PROD-PIN-$1" "$2" "$3" $D/c5-probes-PROD.jsonl http://127.0.0.1:8080 >> $D/c5-run-PROD.log 2>&1; }
mp warm $P/fill_8k.txt 64 || true
for r in 1 2 3 4; do mp s$r $Q/q_code_python.txt 384 || true; done
for r in 1 2 3; do mp 8k-r$r $P/fill_8k.txt 512 || true; done
mp 128k-r1 $P/fill_128k.txt 256 || true
mp 255k-r1 $P/fill_255k.txt 256 || true
kill "$(cat $D/.wd5-PROD 2>/dev/null)" 2>/dev/null
tail -n +$((n0+1)) $LOGF | grep -aE "pool workers|PCIe share|diag-pool|host thread|out of memory|error|Traceback" | cut -c1-420 > $D/c5-log-PROD-PIN.txt
grep -aE "pool workers on logical|host thread" $D/c5-log-PROD-PIN.txt | sort -u | head -3 | cut -c1-300
grep -a "PCIe share" $D/c5-log-PROD-PIN.txt | tail -n 3 | cut -c1-210
grep -a "diag-pool" $D/c5-log-PROD-PIN.txt | tail -n 2 | cut -c1-440
python3 $D/table-c2.py $D/c5-probes-PROD.jsonl PROD-PIN
echo "temp_max=$(awk '{if($3>m)m=$3} END{print m}' $D/c5-temp-PROD.log) $(grep -c THERMAL_STOP $D/c5-temp-PROD.log) thermal_stops"
systemctl cat strata-restored | grep -o -- "--config [^ ]*"
systemctl is-active strata-restored strata-c2 2>&1
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.draw --format=csv,noheader
echo "=== PROD_SWITCH_DONE $(date +%T)"
} > $OUT 2>&1
cat $OUT
