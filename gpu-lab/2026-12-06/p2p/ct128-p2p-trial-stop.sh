#!/usr/bin/env bash
# Restore CT128 assignments before rebooting back to the stock Proxmox entry.
set -euo pipefail

stage=${1:?provide the absolute trial staging directory}
[[ "$stage" = /* && -s "$stage/128.before-p2p.conf" ]]
grep -qw ct128_p2p_trial /proc/cmdline
grep -Fq "mp9: $stage,mp=/mnt/ct128-p2p" /etc/pve/lxc/128.conf
[[ -z "$(grub-editenv /boot/grub/grubenv list)" ]]

if [[ "$(pct status 128)" == 'status: running' ]]; then
    pct shutdown 128 --timeout 90
fi
[[ "$(pct status 128)" == 'status: stopped' ]]
pct set 128 --dev0 "$(cat "$stage/dev0.before-p2p")" --delete dev4,dev5,mp9
cmp "$stage/128.before-p2p.conf" /etc/pve/lxc/128.conf
