#!/usr/bin/env bash
# Run on the Proxmox host. The argument is the absolute GEMM source path.
set -euo pipefail

source_file=${1:?provide the absolute path to gpu-gemm-baseline.cu}
[[ "$source_file" = /* && -s "$source_file" ]]
exec 9>/run/llm-gpu.lock
flock -w 20 9

[[ "$(cat /run/llm-gpu-mode)" == prod ]]
[[ "$(pct status 128)" == 'status: stopped' ]]
if pct config 128 | grep -Eq '^dev[45]:'; then
    echo 'CT128 already has additional GPU assignments' >&2
    exit 1
fi

for ct in 130 131; do
    [[ "$(pct status "$ct")" == 'status: running' ]]
done

set_mode() {
    printf '%s\n' "$1" > /run/llm-gpu-mode.next
    mv /run/llm-gpu-mode.next /run/llm-gpu-mode
}

restore_production() {
    local result=$?
    trap - EXIT
    if [[ "$(pct status 128)" == 'status: running' ]]; then
        pct shutdown 128 --timeout 60 || exit 90
    fi
    if pct config 128 | grep -Eq '^dev[45]:'; then
        pct set 128 --delete dev4,dev5 || exit 91
    fi
    set_mode prod
    for ct in 130 131; do
        if [[ "$(pct status "$ct")" == 'status: stopped' ]]; then
            pct start "$ct" || result=92
        fi
    done
    exit "$result"
}

trap restore_production EXIT
pct shutdown 130 --timeout 90
pct shutdown 131 --timeout 60
for ct in 130 131; do
    [[ "$(pct status "$ct")" == 'status: stopped' ]]
done

left=$(awk '/^Device Minor:/ {print $NF}' /proc/driver/nvidia/gpus/0000:c1:00.0/information)
right=$(awk '/^Device Minor:/ {print $NF}' /proc/driver/nvidia/gpus/0000:01:00.0/information)
[[ "$left" =~ ^[0-9]+$ && "$right" =~ ^[0-9]+$ && "$left" != "$right" ]]
[[ -c "/dev/nvidia$left" && -c "/dev/nvidia$right" ]]
pct set 128 --dev4 "path=/dev/nvidia$left,mode=0666" --dev5 "path=/dev/nvidia$right,mode=0666"
set_mode test
pct start 128

pct exec 128 -- bash -c '
set -euo pipefail
d=$(mktemp -d /root/ct128-gemm.XXXXXX)
export TMPDIR="$d"
cat > "$d/gemm.cu"
/usr/local/cuda-13.5/bin/nvcc -O3 -arch=sm_86 "$d/gemm.cu" -lcublas -o "$d/gemm"
nvidia-smi --query-gpu=pci.bus_id,name,memory.total --format=csv
test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)"
for bus in 00000000:01:00.0 00000000:C1:00.0; do
    uuid=$(nvidia-smi -i "$bus" --query-gpu=uuid --format=csv,noheader)
    temp=$(nvidia-smi -i "$bus" --query-gpu=temperature.gpu --format=csv,noheader,nounits)
    awk -v t="$temp" "BEGIN {exit !(t > 0 && t < 60)}"
    printf "\n%s\n" "$bus"
    timeout 12s env CUDA_VISIBLE_DEVICES="$uuid" LD_LIBRARY_PATH=/usr/local/cuda-13.5/lib64 "$d/gemm"
    nvidia-smi -i "$bus" --query-gpu=temperature.gpu,power.draw --format=csv
done
' < "$source_file"
