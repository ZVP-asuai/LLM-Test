#!/bin/bash
# Final comparison setup: telemetry (2s) + 68C watchdog + QEngine KV8 server
set -u
D=/root/qe-lab/results/final
mkdir -p "$D"
rm -f "$D/STOP68"

# --- telemetry + watchdog (2s sampling, kill-switch at >=68C) ---
cat > "$D/telemon.sh" <<'EOF'
#!/bin/bash
D=/root/qe-lab/results/final
echo "ts,t1,t2,p1,p2,u1,u2,m1,m2" > "$D/telemetry.csv"
while true; do
  ts=$(date +%s)
  L0=$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used --format=csv,noheader,nounits -i 0 | tr -d ' ')
  L1=$(nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used --format=csv,noheader,nounits -i 1 | tr -d ' ')
  IFS=, read -r t1 p1 u1 m1 <<< "$L0"
  IFS=, read -r t2 p2 u2 m2 <<< "$L1"
  echo "$ts,$t1,$t2,$p1,$p2,$u1,$u2,$m1,$m2" >> "$D/telemetry.csv"
  mx=$t1; [ "$t2" -gt "$mx" ] && mx=$t2
  [ "$mx" -ge 68 ] && touch "$D/STOP68"
  sleep 2
done
EOF
chmod +x "$D/telemon.sh"
pkill -f "telemon.sh" 2>/dev/null
nohup "$D/telemon.sh" > "$D/telemon.log" 2>&1 &
echo "TELEMON_PID=$!"

# --- QEngine server KV8 (verified config, FLASH_KV_BITS=8 explicit) ---
cd /root/models-dl/QEngine-pr56
export QE_DEVICES=0,1 CUDA_VISIBLE_DEVICES=0,1 QE_RUNSH_DEVICES=qe
export FLASH_BOX_REPORT=1
export FLASH_NGRAM=q6
export FLASH_PFB_ALIAS=0 FLASH_PFB_BIG=8192
export FLASH_MAX_SEQS=1
export FLASH_KV=vram FLASH_KV_BITS=8
nohup server/run.sh 8080 --model "/mnt/models-store/Qwen 3.8V Flash Next/QEngine-v1.3.4.1" --max-ctx 262144 > "$D/qe-kv8-server.log" 2>&1 &
echo "QE_SERVER_PID=$!"
echo "SETUP_DONE $(date -Is)"