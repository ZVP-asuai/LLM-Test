D=/root/strata-research-20261208; D2=/var/lib/strata-data/strata-research-20261208; R=/var/lib/strata-data/strata-restored-20261208; LOGF=$R/server.log
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
P=/root/qe-lab/prompts; Q=/root/q-strata; OUT=$D/c4-probes-C8.jsonl; CON=$D/chain-C8.console
UNIT=strata-c2; touch "$D/server-c2-C8.log"; chmod 666 "$D/server-c2-C8.log"
echo "=== CHAIN_START C8 $(date +%T) tags: PIN3 (manual, PIN config c2-PIN.json; A-side under CT131 load)" > $CON
systemctl reset-failed $UNIT 2>/dev/null; systemctl stop $UNIT 2>/dev/null; systemctl stop strata-restored || true; sleep 8
systemd-run --unit=$UNIT --collect -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=600 -p TimeoutStopSec=6 -p WorkingDirectory="$C" -p StandardOutput=append:"$D/server-c2-C8.log" -p StandardError=append:"$D/server-c2-C8.log" -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID "$C/python/bin/python3.12" -m serve.server --engine strata --config "$D2/c2-PIN.json" --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer --host 127.0.0.1 --port 8083 --parallel 1 --lazy --offline --no-fit-max-tokens >/dev/null 2>&1
code=000; for i in $(seq 1 30); do code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8083/v1/models || true); [ "$code" = 200 ] && break; sleep 4; done
echo "T0 $(date +%T) API_8083=$code" | tee -a $CON
WEND=$(date -d "today 01:05:45" +%s); END1=$(date -d "today 01:06:00" +%s); END2=$(date -d "today 01:06:08" +%s)
mp() { t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1); [ "$t" -ge 70 ] && { echo "THERMAL_STOP $1 $t" >> $D/c4-run-C8.log; return 1; }; NONCE=0 python3 $D/parC2.py 1 "$1" "$2" "$3" "$OUT" http://127.0.0.1:8083 >> $D/c4-run-C8.log 2>&1; }
( while [ "$(date +%s)" -lt "$WEND" ]; do NONCE=0 python3 $D/parC2.py 1 C8-PIN3-warm $P/fill_8k.txt 64 $OUT http://127.0.0.1:8083 >> $D/c4-run-C8.log 2>&1; break; done ) &
WP=$!; while kill -0 $WP 2>/dev/null; do [ "$(date +%s)" -gt "$WEND" ] && { echo "WARM_ABORT $(date +%T)" >> $CON; pkill -f "parC2.py 1 C8-PIN3-war[m]"; break; }; sleep 2; done
echo "T1 $(date +%T) warm stage over" | tee -a $CON
for r in 1 2 3 4; do [ "$(date +%s)" -le "$END1" ] && mp C8-PIN3-s$r $Q/q_code_python.txt 384; done
for r in 1 2 3; do [ "$(date +%s)" -le "$END2" ] && mp C8-PIN3-8k-r$r $P/fill_8k.txt 512; done
echo "T2 $(date +%T) probes end" | tee -a $CON
nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used,pcie.link.gen.current --format=csv,noheader > $D/c4-vram-C8-PIN3.txt
n0=$(grep -an "engine started" $LOGF | tail -n 1 | cut -d: -f1)
tail -n +$((n0+1)) "$LOGF" | grep -aE "PCIe share|diag-pool|generated in|CPU workers|pool workers|aux|out of memory|error|unrecognized|unknown option|Traceback" | cut -c1-420 > $D/c4-log-C8-PIN3.txt
{ echo "--- C8-PIN3 rc=0"; grep -a "PCIe share" $D/c4-log-C8-PIN3.txt | tail -n 3 | cut -c1-210; echo "=== C8-PIN3_DONE $(date +%T)"; } >> $CON
grep -a '"summary"' $OUT | python3 -c "
import json,sys
for l in sys.stdin:
    s=json.loads(l)['summary']; print('%-16s tok/s %6.1f tokens %4d wall %5.1f fin %s' % (s['tag'], s['agg_decode_correct_tok_s'], s['total_tokens'], s['wall_s'], s['finishes'][0]))"
grep -aE "the CPU pool takes|pool workers on logical" $D/c4-log-C8-PIN3.txt | sed -E 's/.*takes ([0-9]+) us per missed expert \(([0-9.]+) GB\/s.*pcie_frac ([0-9.]+) \(was ([0-9.]+).*/POOL \1 us \2 GB\/s frac \3 (was \4)/; s/.*logical processors ([0-9,]+), the host thread on ([0-9]+).*/PLACE workers \1 host \2/' | tail -n 5
grep -a "diag-pool (running)" $D/c4-log-C8-PIN3.txt | tail -n 1 | cut -c1-300
systemctl stop $UNIT; sleep 8
if systemctl start strata-restored 2>/dev/null; then echo RESTART_VIA_START >> $CON; else
  echo RECREATING_UNIT >> $CON
  systemd-run --unit=strata-restored --collect -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6 -p WorkingDirectory="$C" -p StandardOutput=append:"$R/server.log" -p StandardError=append:"$R/server.log" -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID "$C/python/bin/python3.12" -m serve.server --engine strata --config "$R/config-run.json" --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens >/dev/null 2>&1
fi
code=000; for i in $(seq 1 24); do code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models || true); [ "$code" = 200 ] && break; sleep 5; done
echo "=== CHAIN_DONE C8 $(date +%T) ===" >> $CON
echo "T3 $(date +%T) units: $(systemctl is-active strata-restored $UNIT | tr '\n' ' ') api8080=$code stray: $(pgrep -fa 'chain-cycle|c3-sampler|dmon|parC2|c4-watch|nvidia-smi --query|strata-host' | cut -c1-60 | tr '\n' ';')"
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.limit --format=csv,noheader | tr '\n' ';'; echo; sha256sum $R/config-run.json | cut -c1-24
