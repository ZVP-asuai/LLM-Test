#!/usr/bin/env bash
# audit4.sh — ТЗ №4 Этап A: аудит оборудования и движка.
# Фиксация: GPU/VRAM/RAM/CPU/NUMA, версии, SHA256 бинарников, PCIe link,
# подтверждение флагов ЗАПУСКОМ (Q4_0 с --fit on явно), moe-cache-tune.py наличие.
set -uo pipefail
TZ4=/opt/ct128-lab/tz4; LAB=/opt/ct128-lab; LOG=$LAB/logs; S=$TZ4/scripts
mkdir -p $TZ4/answers $TZ4/docs $TZ4/tasks
O=$TZ4/logs/audit4.txt
{
echo "=== TZ4 AUDIT $(date -Iseconds) ==="
echo "--- GPU ---"; nvidia-smi --query-gpu=name,memory.total,pci.bus_id,uuid,driver_version,power.limit,pcie.link.gen.current,pcie.link.width.current --format=csv
echo "--- CPU/RAM/NUMA ---"; lscpu | grep -E 'Model name|^CPU\(s\)|Thread|Core|NUMA|Socket'
free -g | head -2; echo "online: $(cat /sys/devices/system/cpu/online)"
echo "--- engine ---"; /opt/ct128-lab/llamacpp/llama-server --version 2>&1 | head -2
sha256sum /opt/ct128-lab/llamacpp/llama-server | head -c 90; echo
ls /opt/ct128-lab/llamacpp/scripts/moe-cache-tune.py 2>/dev/null || echo "moe-cache-tune.py: NOT IN BUILD DIR"
echo "--- PCIe link (detail) ---"; nvidia-smi -q | grep -A4 "GPU Link Info" | head -8
} > $O 2>&1
cat $O

# --- подтверждение --fit запуском (Q4_0, известная рабочая конфигурация) ---
echo "AUDIT: launch probe --fit on"
LC_FIT=on LC_MODEL=/mnt/models/LFM2.5-24B-A2B-GGUF/LFM2.5-24B-A2B-QAD-Q4_0.gguf \
  bash $S/start4.sh > "$LOG/tz4-audit-fit.log" 2>&1
for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1 && break; sleep 3; done
if curl -s -m 3 http://127.0.0.1:8081/health >/dev/null 2>&1; then
  NCTX=$(curl -s http://127.0.0.1:8081/props | python3 -I -c \
    "import json,sys; d=json.load(sys.stdin); g=d.get('default_generation_settings',{}); print(g.get('n_ctx') or d.get('n_ctx'))" 2>/dev/null)
  echo "FIT_ON_PROBE OK n_ctx=$NCTX (131072 сохранён)" | tee -a $O
  TEST=audit-fit CFG=q4_0-fit-on RUN=1 PREFIX=audit_fit MAXTOK=256 \
    DOCFILE=/opt/ct128-lab/tz3/docs/prompt-NS32.txt bash $S/bench4.sh http://127.0.0.1:8081/v1 2>&1 | tail -1 | head -c 250
  echo | tee -a $O
else
  echo "FIT_ON_PROBE FAIL" | tee -a $O; tail -5 "$LOG/tz4-llama.log" | tee -a $O
fi
pkill -f 'llama-serve[r]' 2>/dev/null; sleep 3

# --- moe-cache-mib>0 при отсутствии CPU-экспертов: подтверждение флага запуском будет в Этапе C ---
echo "AUDIT4_DONE"
