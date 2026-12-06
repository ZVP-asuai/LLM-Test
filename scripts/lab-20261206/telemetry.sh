#!/bin/bash
# telemetry.sh OUT_CSV — фоновый опрос GPU раз в секунду, пока существует флаг-файл.
# Использование: TELEMETRY_FLAG=/tmp/tele.stop ./telemetry.sh out.csv &
out="$1"; flag="${TELEMETRY_FLAG:-/tmp/telemetry-on}"
echo "timestamp,power_W,core_C,mem_C,gpu_util,mem_util,sm_MHz,mem_MHz,used_MiB,pcie_gen" > "$out"
while [ ! -f "${TELEMETRY_FLAG:-/tmp/tele.stop}" ]; do
  nvidia-smi --query-gpu=timestamp,power.draw,temperature.gpu,temperature.memory,utilization.gpu,utilization.memory,clocks.sm,clocks.mem,memory.used,pcie.link.gen.current --format=csv,noheader,nounits >> "$out" 2>/dev/null
  sleep 1
done
