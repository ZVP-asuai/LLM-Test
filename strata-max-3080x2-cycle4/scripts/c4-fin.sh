D=/root/strata-research-20261208; R=/var/lib/strata-data/strata-restored-20261208; LOGF=$R/server.log
C=/var/lib/strata-data/ct128-lab-20261130/engines/strata-control-0.1.70-linux-x86_64
P=/root/qe-lab/prompts; Q=/root/q-strata; OUT=$D/c4-probes-C7.jsonl
kill "$(cat $D/.wd-C7 2>/dev/null)" 2>/dev/null; pkill -f "chain-cycle4b.s[h] C7"; pkill -f "c4-watch-c6.s[h]"; sleep 1
echo "T0 $(date +%T) control procs: $(pgrep -fa 'chain-cycle|c4-watch' | cut -c1-80 | tr '\n' ';')"
echo "units: $(systemctl is-active strata-c2 strata-restored | tr '\n' ' ') | $(nvidia-smi --query-gpu=index,memory.used,temperature.gpu --format=csv,noheader | tr '\n' ';')"
tail -n 4 $D/chain-C7.console | cut -c1-160
for i in $(seq 1 70); do grep -aq '"C7-PIN2-warm"' $OUT 2>/dev/null && break; [ "$(date +%s)" -gt "$(date -d 'today 00:58:25' +%s)" ] && break; sleep 3; done
echo "T1 $(date +%T) warm stage over"
END1=$(date -d "today 00:58:54" +%s); END2=$(date -d "today 00:59:00" +%s)
mp() { t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | sort -n | tail -1 | cut -d. -f1); [ "$t" -ge 70 ] && { echo "THERMAL_STOP $1 $t" >> $D/c4-run-C7.log; return 1; }; NONCE=0 python3 $D/parC2.py 1 "$1" "$2" "$3" "$OUT" http://127.0.0.1:8083 >> $D/c4-run-C7.log 2>&1; }
for r in 1 2 3 4; do [ "$(date +%s)" -le "$END1" ] && mp C7-PIN2-s$r $Q/q_code_python.txt 384; done
for r in 1 2 3; do [ "$(date +%s)" -le "$END2" ] && mp C7-PIN2-8k-r$r $P/fill_8k.txt 512; done
echo "T2 $(date +%T) probes end"
sleep 2; nvidia-smi --query-gpu=index,temperature.gpu,power.draw,memory.used,pcie.link.gen.current --format=csv,noheader > $D/c4-vram-C7-PIN2.txt
n0=$(grep -an "engine started" $LOGF | tail -n 1 | cut -d: -f1)
tail -n +$((n0+1)) "$LOGF" | grep -aE "PCIe share|diag-pool|generated in|CPU workers|pool workers|aux|resident|free with|drafter|MTP|DFlash|drafts|accepted|declined|out of memory|error|prompt chunk|unrecognized|unknown option|Traceback" | cut -c1-420 > $D/c4-log-C7-PIN2.txt
{ echo "--- C7-PIN2 rc=0 (manual battery: chain control stopped by operator to extend the deadline; 4 short + 8K probes)"; grep -a "PCIe share" $D/c4-log-C7-PIN2.txt | tail -n 3 | cut -c1-210; echo "=== C7-PIN2_DONE $(date +%T)"; } >> $D/chain-C7.console
systemctl stop strata-c2; sleep 8
if systemctl start strata-restored 2>/dev/null; then echo RESTART_VIA_START >> $D/chain-C7.console; else
  echo RECREATING_UNIT >> $D/chain-C7.console
  systemd-run --unit=strata-restored --collect -p User=strata -p Group=strata -p LimitMEMLOCK=infinity -p RuntimeMaxSec=43200 -p TimeoutStopSec=6 -p WorkingDirectory="$C" -p StandardOutput=append:"$R/server.log" -p StandardError=append:"$R/server.log" -E HOME=/opt/strata-0221 -E CUDA_DEVICE_ORDER=PCI_BUS_ID "$C/python/bin/python3.12" -m serve.server --engine strata --config "$R/config-run.json" --tokenizer /var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer --host 127.0.0.1 --port 8080 --parallel 1 --lazy --offline --no-fit-max-tokens
fi
code=000; for i in $(seq 1 24); do code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/models || true); [ "$code" = 200 ] && break; sleep 5; done
echo "API_8080=$code" >> $D/chain-C7.console; echo "=== CHAIN_DONE C7 $(date +%T) ===" >> $D/chain-C7.console
kill 86516 86517 2>/dev/null; pkill -f "c3-sampler3.py"; pkill -f "pcie.link.gen.current"; sleep 1
echo "T3 $(date +%T) | units: $(systemctl is-active strata-restored strata-c2 | tr '\n' ' ') | api8080=$code"
echo "=PROCS= $(pgrep -fa 'chain-cycle|c3-sampler|dmon|parC2|c4-watch|nvidia-smi|strata' | cut -c1-100 | tr '\n' ';')"
nvidia-smi --query-gpu=index,memory.used,temperature.gpu,power.draw,power.limit --format=csv,noheader
sha256sum $R/config-run.json | cut -c1-80
echo "temp max cycle4: $(cat $D/c4-temp-C*.log | awk '$3>m{m=$3} END{print m}') C"
tail -n 5 $D/chain-C7.console | cut -c1-200
