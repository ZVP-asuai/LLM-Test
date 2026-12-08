#!/bin/bash
# stage8-chain.sh — финальный конфиг (KV8, seqs=1, PL 280): рестарт -> par4 -> cold ladder -> warm ladder -> quality battery
set -u
D=/root/qe-lab/results/stage12
OLD=$(pgrep -f "server/app[.]py --host" | head -1)
if [ -n "$OLD" ]; then
  CH=$(pgrep -P "$OLD" | tr '\n' ' ')
  echo "Stopping PID=$OLD children=$CH"
  kill $OLD $CH 2>/dev/null
  sleep 5
fi
cd /root/models-dl/QEngine-pr56
export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
export FLASH_BOX_REPORT=1 FLASH_NGRAM=q6 FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
export FLASH_KV=vram FLASH_KV_BITS=8 FLASH_MAX_SEQS=1
rm -f "$D/STOP68"
nohup server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" --max-ctx 262144 > "$D/qe-final-server.log" 2>&1 &
echo "RESTART final seqs=1 pid=$! $(date -Is)"
READY=0
for i in $(seq 1 72); do
  if curl -s -m 3 http://127.0.0.1:8080/v1/models 2>/dev/null | grep -q qwen3.8; then READY=1; break; fi
  sleep 5
done
if [ "$READY" != "1" ]; then echo "NOT READY"; tail -5 "$D/qe-final-server.log"; exit 1; fi
echo "READY $(date -Is)"
grep -oE "[0-9]+ sequence slots over a pool of [0-9]+ periods" "$D/qe-final-server.log" | head -1

# par4 при seqs=1 (4 simultaneous, ТЗ этап 6)
P=/root/qe-lab/prompts/st6-s1
for sz in 8k 32k; do
  f="$P/s8par4-$sz.txt"
  { echo "[nonce s8par4-$sz $(date +%s%N)]"; cat "/root/qe-lab/prompts/fill_$sz.txt"; } > "$f"
  echo "--- par4 $sz @ seqs=1"
  python3 /root/qe-lab/final-probe4.py par4 "s8par4-$sz" "$f" 256 "$D/st6-s1-probes.jsonl" 2>&1 | tail -1
done

# Этап 8: холодная лестница (документируется отдельно), затем тёплая (основные числа)
/root/qe-lab/stage8-battery.sh cold > "$D/s8-cold.log" 2>&1
echo "S8_COLD_RC=$? $(date -Is)"
/root/qe-lab/stage8-battery.sh warm > "$D/s8-warm.log" 2>&1
echo "S8_WARM_RC=$? $(date -Is)"

# Этап 9: quality battery на финальной конфигурации
python3 /root/qe-lab/s10-battery.py --url http://127.0.0.1:8080/v1 --variant final --outdir "$D/quality-final" > "$D/quality-final.log" 2>&1
echo "QUALITY_RC=$? $(date -Is)"
tail -3 "$D/quality-final.log" 2>/dev/null
echo "STAGE8_CHAIN_DONE $(date -Is)"