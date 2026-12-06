#!/usr/bin/env bash
# Run on the Proxmox host after starting the dedicated P2P boot entry.
set -euo pipefail

stage=${1:?provide the absolute trial staging directory}
[[ "$stage" = /* && -d "$stage/trial-lib" ]]
grep -qw ct128_p2p_trial /proc/cmdline
grep -qw iommu=pt /proc/cmdline
[[ "$(uname -r)" == 7.0.14-32-pve ]]
[[ -z "$(grub-editenv /boot/grub/grubenv list)" ]]
[[ "$(systemctl is-active geforce-bar1-resize.service)" == active ]]
case "$(systemctl is-enabled pve-guests.service || true)" in
    masked|masked-runtime) ;;
    *) echo 'Autostart is not masked for the trial' >&2; exit 1 ;;
esac
if pct list | awk 'NR > 1 && $2 == "running" {found=1} END {exit !found}'; then
    echo 'At least one LXC is already running' >&2
    exit 1
fi
if qm list | awk 'NR > 1 && $3 == "running" {found=1} END {exit !found}'; then
    echo 'At least one VM is already running' >&2
    exit 1
fi
if pct config 128 | grep -Eq '^(dev[45]|mp9):'; then
    echo 'CT128 trial slots are already occupied' >&2
    exit 1
fi

cd "$stage"
sha256sum -c modules.sha256
cp /etc/pve/lxc/128.conf "$stage/128.before-p2p.conf"
sed -n 's/^dev0: //p' "$stage/128.before-p2p.conf" > "$stage/dev0.before-p2p"
[[ -s "$stage/dev0.before-p2p" ]]

for module in nvidia_peermem nvidia_drm nvidia_uvm nvidia_modeset nvidia; do
    if [[ -d "/sys/module/$module" ]]; then rmmod "$module"; fi
done

gpu_keys='pci=0000:01:00.0;RMForceStaticBar1=0;pci=0000:c1:00.0;RMForceStaticBar1=0;pci=0000:81:00.0;RMDynBar1P2PEnable=0;pci=0000:82:00.0;RMDynBar1P2PEnable=0;'
insmod "$stage/kernel-open/nvidia.ko" "NVreg_RegistryDwordsPerDevice=$gpu_keys" NVreg_EnableResizableBar=0
insmod "$stage/kernel-open/nvidia-uvm.ko" uvm_disable_hmm=1
grep -Fq '615.71.09' /proc/driver/nvidia/version

for bus in 01:00.0 81:00.0 82:00.0 c1:00.0; do
    minor=$(awk '/^Device Minor:/ {print $NF}' "/proc/driver/nvidia/gpus/0000:$bus/information")
    [[ "$minor" =~ ^[0-9]+$ ]]
    nvidia-modprobe -u -c="$minor"
    [[ -c "/dev/nvidia$minor" ]]
done

export LD_LIBRARY_PATH="$stage/trial-lib"
smi="$stage/userspace-615/nvidia-smi"
"$smi" --query-gpu=pci.bus_id,name,driver_version --format=csv
"$smi" topo -p2p r
"$smi" topo -p2p w

left=$(awk '/^Device Minor:/ {print $NF}' /proc/driver/nvidia/gpus/0000:c1:00.0/information)
right=$(awk '/^Device Minor:/ {print $NF}' /proc/driver/nvidia/gpus/0000:01:00.0/information)
guard_gpu=$(awk '/^Device Minor:/ {print $NF}' /proc/driver/nvidia/gpus/0000:82:00.0/information)
unset LD_LIBRARY_PATH

chmod 0755 "$stage"
pct set 128 --dev0 "path=/dev/nvidia$guard_gpu,mode=0666" \
    --dev4 "path=/dev/nvidia$left,mode=0666" --dev5 "path=/dev/nvidia$right,mode=0666" \
    --mp9 "$stage,mp=/mnt/ct128-p2p,ro=1,backup=0"
printf 'test\n' > /run/llm-gpu-mode
pct start 128
