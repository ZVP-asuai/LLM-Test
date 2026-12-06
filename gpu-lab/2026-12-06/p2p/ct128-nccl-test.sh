#!/usr/bin/env bash
# Run inside CT128 after building all_reduce_perf.
set -euo pipefail
stage=/mnt/ct128-p2p
cuda=/usr/local/cuda-13.0
root=/root/ct128-nccl-2.28.9-trial
smi="$stage/userspace-615/nvidia-smi"
export LD_LIBRARY_PATH="$stage/trial-lib:$cuda/lib64:$root/nccl/lib"
export NCCL_DEBUG=INFO NCCL_DEBUG_SUBSYS=INIT,GRAPH,P2P,SHM
export NCCL_P2P_LEVEL=SYS NCCL_IB_DISABLE=1 NCCL_SHM_DISABLE=0 NCCL_CUMEM_HOST_ENABLE=0
ids=00000000:01:00.0,00000000:C1:00.0
export CUDA_VISIBLE_DEVICES=$("$smi" -i "$ids" --query-gpu=uuid --format=csv,noheader | paste -sd,)
temperatures_ok() {
    "$smi" -i "$ids" --query-gpu=temperature.gpu --format=csv,noheader,nounits |
        awk 'NF != 1 || $1 <= 0 || $1 >= 65 {bad=1} END {exit (NR != 2 || bad)}'
}
status=0
for disabled in 0 1; do
    temperatures_ok
    printf '\n== NCCL All-Reduce NCCL_P2P_DISABLE=%s ==\n' "$disabled"
    timeout --kill-after=3 70 env NCCL_P2P_DISABLE="$disabled" "$root/build/all_reduce_perf" \
        -b 1M -e 128M -f 2 -g 2 -w 5 -n 15 -c 1 &
    job=$!
    while kill -0 "$job" 2>/dev/null; do
        if ! temperatures_ok; then kill -TERM "$job"; wait "$job" || true; exit 75; fi
        sleep 1
    done
    wait "$job" || status=$?
done
"$smi" -i "$ids" --query-gpu=pci.bus_id,temperature.gpu --format=csv
exit "$status"
